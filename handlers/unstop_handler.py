import asyncio
import random
from typing import List, Optional
from patchright.async_api import async_playwright, Page
from utils.browser_factory import create_browser_context
from utils.job_parser import parse_unstop_date, deduplicate

UNSTOP_JOBS_URL = "https://unstop.com/jobs"
UNSTOP_HACKATHONS_URL = "https://unstop.com/hackathons"
UNSTOP_COMPETITIONS_URL = "https://unstop.com/competitions"


# ── Helpers ────────────────────────────────────────────────────────────────

async def slow_type(page: Page, selector: str, text: str):
    await page.click(selector)
    await page.fill(selector, "")
    await asyncio.sleep(0.3)
    await page.type(selector, text, delay=random.randint(60, 130))


async def dismiss_popups(page: Page):
    """Unstop frequently shows login/signup modals on load. Try to close them."""
    close_selectors = [
        "button[aria-label='Close']",
        ".modal-close",
        "[class*='close-btn']",
        "button:has-text('×')",
        ".close",
    ]
    for sel in close_selectors:
        try:
            btn = page.locator(sel).first
            if await btn.is_visible(timeout=1500):
                await btn.click()
                await asyncio.sleep(0.5)
                print(f"[Unstop] Dismissed popup via '{sel}'")
                return
        except Exception:
            continue


async def scroll_page(page: Page, max_scrolls: int = 15):
    """Unstop uses infinite scroll / lazy-loaded cards, same approach as Naukri."""
    prev_count = 0
    stable_rounds = 0

    for i in range(max_scrolls):
        await page.evaluate("window.scrollBy(0, 500)")
        await asyncio.sleep(random.uniform(0.6, 1.0))

        cards = await page.query_selector_all("[class*='single_profile'], .listing_card, [class*='opp-card']")
        current_count = len(cards)

        if current_count != prev_count:
            print(f"  [scroll] round {i+1}: {current_count} cards (+{current_count - prev_count})")
            stable_rounds = 0
        else:
            stable_rounds += 1
            if stable_rounds >= 3:
                print(f"  [scroll] stable at {current_count} cards, done")
                break

        at_bottom = await page.evaluate(
            "window.scrollY + window.innerHeight >= document.body.scrollHeight - 150"
        )
        if at_bottom:
            await asyncio.sleep(1.2)
            print(f"  [scroll] reached page bottom at {current_count} cards")
            break

        prev_count = current_count


async def extract_cards(page: Page, source_label: str, max_age_days: Optional[int]) -> List[dict]:
    """
    Extract job/internship/hackathon/competition cards from the current page state.
    Unstop's card markup varies by listing type, so we try several fallback selectors
    at every step rather than relying on one fixed class name.
    """
    results = []

    await scroll_page(page)

    card_selector_candidates = [
        "[class*='single_profile']",
        ".listing_card",
        "[class*='opp-card']",
        "[class*='card_wrapper']",
    ]

    cards = []
    for sel in card_selector_candidates:
        cards = await page.query_selector_all(sel)
        if cards:
            print(f"[Unstop] Using card selector '{sel}' — found {len(cards)} cards")
            break

    if not cards:
        print("[Unstop] No cards matched any known selector")
        return results

    for card in cards:
        try:
            title_el = (
                await card.query_selector("h2") or
                await card.query_selector("h3") or
                await card.query_selector("[class*='title']") or
                await card.query_selector("a[class*='title']")
            )
            title = (await title_el.inner_text()).strip() if title_el else None

            link_el = await card.query_selector("a")
            apply_url = await link_el.get_attribute("href") if link_el else None
            if apply_url and apply_url.startswith("/"):
                apply_url = f"https://unstop.com{apply_url}"

            company_el = (
                await card.query_selector("[class*='company']") or
                await card.query_selector("[class*='organisation']") or
                await card.query_selector("[class*='host']")
            )
            company = (await company_el.inner_text()).strip() if company_el else None

            location_el = (
                await card.query_selector("[class*='location']") or
                await card.query_selector("[class*='city']")
            )
            location = (await location_el.inner_text()).strip() if location_el else None

            date_el = (
                await card.query_selector("[class*='posted']") or
                await card.query_selector("[class*='date']") or
                await card.query_selector("time")
            )
            posted_date = None
            if date_el:
                date_text = (await date_el.inner_text()).strip()
                posted_date = parse_unstop_date(date_text)

            if not title or not apply_url:
                continue

            if max_age_days is not None and posted_date:
                from datetime import date as date_cls
                try:
                    posted_dt = date_cls.fromisoformat(posted_date)
                    age_days = (date_cls.today() - posted_dt).days
                    if age_days > max_age_days:
                        continue
                except ValueError:
                    pass

            results.append({
                "title":           title,
                "company":         company,
                "location":        location,
                "applyUrl":        apply_url,
                "postedDate":      posted_date,
                "description":     None,
                "experienceRange": None,
                "experienceMin":   None,
                "experienceMax":   None,
                "source":          source_label,
            })

        except Exception as e:
            print(f"[Unstop] Card parse error: {e}")
            continue

    return results


async def apply_keyword_search(page: Page, keyword: str):
    search_selectors = [
        "input[placeholder*='Search']",
        "input[type='search']",
        "input[class*='search']",
    ]
    for sel in search_selectors:
        try:
            await page.wait_for_selector(sel, timeout=5000)
            await slow_type(page, sel, keyword)
            await asyncio.sleep(random.uniform(1, 1.5))
            await page.keyboard.press("Enter")
            await asyncio.sleep(random.uniform(3, 5))
            print(f"[Unstop] Searched keyword '{keyword}' via '{sel}'")
            return True
        except Exception:
            continue
    print(f"[Unstop] Could not locate search box for keyword '{keyword}'")
    return False


async def apply_date_filter(page: Page, filter_label: str):
    """
    Try to apply a 'posted within' style filter (e.g. 'Last 24 hours', 'This week').
    Unstop's filter UI varies between listing types, so this is best-effort —
    if it fails, we still extract whatever's on the page and rely on
    client-side max_age_days filtering as the real guarantee of freshness.
    """
    try:
        filter_trigger = page.locator(
            "button:has-text('Filter'), [class*='filter-btn'], [class*='sort']"
        ).first
        await filter_trigger.click(timeout=4000)
        await asyncio.sleep(1)

        option = page.locator(f"text='{filter_label}'").first
        await option.click(timeout=4000)
        await asyncio.sleep(random.uniform(2, 3))
        print(f"[Unstop] Applied date filter '{filter_label}'")
        return True
    except Exception as e:
        print(f"[Unstop] Date filter '{filter_label}' not applied ({e}) — "
              f"relying on client-side date filtering instead")
        return False


async def scrape_listing_page(
    page: Page,
    url: str,
    keyword: str,
    source_label: str,
) -> List[dict]:
    """
    Run the two-pass freshness scrape (last 24h, then last 7 days) against
    a single Unstop listing page (jobs, hackathons, or competitions).
    """
    print(f"[Unstop] Navigating to {url}")
    await page.goto(url, wait_until="domcontentloaded", timeout=30000)
    await asyncio.sleep(random.uniform(3, 5))

    await dismiss_popups(page)

    if keyword:
        await apply_keyword_search(page, keyword)
        await dismiss_popups(page)

    # ── PASS 1: Last 24 hours ──────────────────────────────────────────
    print(f"[Unstop] {source_label} PASS 1: Last 24 hours")
    await apply_date_filter(page, "Last 24 hours")
    batch1 = await extract_cards(page, source_label, max_age_days=1)
    print(f"[Unstop] {source_label} PASS 1 done: {len(batch1)} results")

    # ── PASS 2: Last 7 days ────────────────────────────────────────────
    print(f"[Unstop] {source_label} PASS 2: Last 7 days")
    await apply_date_filter(page, "This week")
    batch2 = await extract_cards(page, source_label, max_age_days=7)
    print(f"[Unstop] {source_label} PASS 2 done: {len(batch2)} results")

    return deduplicate(batch1 + batch2)


async def scrape_unstop(
    keyword: str,
    location: str = "India",
    include_jobs: bool = True,
    include_hackathons: bool = True,
) -> List[dict]:
    """
    Scrape Unstop for jobs/internships and/or hackathons/competitions.

    Args:
        keyword: search term (e.g. "java developer")
        location: currently informational only — Unstop's location filter
                   selectors are not yet verified; client-side keyword/date
                   filtering is the reliable guarantee here.
        include_jobs: scrape /jobs (jobs + internships)
        include_hackathons: scrape /hackathons and /competitions
    """
    all_jobs: List[dict] = []

    async with async_playwright() as p:
        context = await create_browser_context(p)
        page = await context.new_page()

        try:
            print(f"[Unstop] Starting | keyword={keyword} | location={location} "
                  f"| jobs={include_jobs} | hackathons={include_hackathons}")

            if include_jobs:
                jobs_results = await scrape_listing_page(
                    page, UNSTOP_JOBS_URL, keyword, source_label="unstop_jobs"
                )
                all_jobs.extend(jobs_results)

            if include_hackathons:
                hackathon_results = await scrape_listing_page(
                    page, UNSTOP_HACKATHONS_URL, keyword, source_label="unstop_hackathons"
                )
                all_jobs.extend(hackathon_results)

                competition_results = await scrape_listing_page(
                    page, UNSTOP_COMPETITIONS_URL, keyword, source_label="unstop_competitions"
                )
                all_jobs.extend(competition_results)

            all_jobs = deduplicate(all_jobs)
            print(f"[Unstop] Total after dedup across all sections: {len(all_jobs)} results")

        except Exception as e:
            print(f"[Unstop] Scrape failed: {e}")
            import traceback
            traceback.print_exc()

        finally:
            await page.close()
            await context.close()

    return all_jobs


async def run_unstop_scrape(keyword: str, location: str = "India") -> dict:
    """
    Entry point called from main.py router.
    Returns {"jobs": [...]} matching JobExtractionResult shape.
    """
    jobs = await scrape_unstop(keyword=keyword, location=location)
    return {"jobs": jobs}