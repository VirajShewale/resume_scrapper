import asyncio
import random
from datetime import date, timedelta
from typing import List
from patchright.async_api import async_playwright, Page
from utils.browser_factory import create_browser_context
from utils.job_parser import deduplicate


# ── Helpers ────────────────────────────────────────────────────────────────

async def slow_type(page: Page, selector: str, text: str):
    await page.click(selector)
    await page.fill(selector, "")
    await asyncio.sleep(0.3)
    await page.type(selector, text, delay=random.randint(60, 130))


def parse_naukri_date(text: str) -> str | None:
    if not text:
        return None
    text = text.lower().strip()
    today = date.today()

    if any(k in text for k in ["just now", "today", "few hours", "hour"]):
        return today.isoformat()
    if "day" in text:
        digits = "".join(c for c in text if c.isdigit())
        if digits:
            days = int(digits)
            if days > 14:
                return None
            return (today - timedelta(days=days)).isoformat()
    if "month" in text or "week" in text:
        return None
    return None


async def scroll_page(page: Page, max_scrolls: int = 20):
    prev_count = 0
    stable_rounds = 0

    for i in range(max_scrolls):
        await page.evaluate("window.scrollBy(0, 400)")
        await asyncio.sleep(random.uniform(0.6, 1.0))

        cards = await page.query_selector_all(".srp-jobtuple-wrapper")
        if not cards:
            cards = await page.query_selector_all("[data-job-id]")
        current_count = len(cards)

        if current_count != prev_count:
            print(f"  [scroll] round {i+1}: {current_count} cards (+{current_count - prev_count})")
            stable_rounds = 0
        else:
            stable_rounds += 1
            if stable_rounds >= 4:
                print(f"  [scroll] stable at {current_count} cards, done")
                break

        at_bottom = await page.evaluate(
            "window.scrollY + window.innerHeight >= document.body.scrollHeight - 100"
        )
        if at_bottom:
            await asyncio.sleep(1.5)
            print(f"  [scroll] reached page bottom at {current_count} cards")
            break

        prev_count = current_count


async def extract_cards(page: Page) -> List[dict]:
    jobs = []

    await scroll_page(page)

    cards = await page.query_selector_all(".srp-jobtuple-wrapper")
    if not cards:
        cards = await page.query_selector_all("[data-job-id]")

    print(f"[Naukri] Extracting {len(cards)} cards")

    for card in cards:
        try:
            title_el = (
                await card.query_selector("h2 a.title") or
                await card.query_selector("h2 a") or
                await card.query_selector("a.title")
            )
            title = (await title_el.inner_text()).strip() if title_el else None
            apply_url = await title_el.get_attribute("href") if title_el else None

            company_el = (
                await card.query_selector("a.comp-name") or
                await card.query_selector(".comp-dtls-wrap a:first-child")
            )
            company = (await company_el.inner_text()).strip() if company_el else None

            location_el = (
                await card.query_selector("span.locWdth") or
                await card.query_selector(".loc-wrap span")
            )
            location = (await location_el.inner_text()).strip() if location_el else None

            exp_el = (
                await card.query_selector("span.expwdth") or
                await card.query_selector(".exp-wrap span")
            )
            experience_range = (await exp_el.inner_text()).strip() if exp_el else None

            exp_min, exp_max = None, None
            if experience_range:
                parts = experience_range.lower().replace("yrs", "").replace("yr", "").strip().split("-")
                try:
                    if len(parts) == 2:
                        exp_min = int(parts[0].strip())
                        exp_max = int(parts[1].strip())
                    elif len(parts) == 1 and parts[0].strip().isdigit():
                        exp_min = int(parts[0].strip())
                except ValueError:
                    pass

            posted_date = None
            date_el = (
                await card.query_selector(".job-post-day") or
                await card.query_selector("span.date") or
                await card.query_selector("[class*='date']") or
                await card.query_selector(".tags-gt span:last-child")
            )
            if date_el:
                date_text = (await date_el.inner_text()).strip()
                posted_date = parse_naukri_date(date_text)

            if not posted_date:
                spans = await card.query_selector_all("span")
                for span in spans:
                    txt = (await span.inner_text()).strip()
                    if any(k in txt.lower() for k in
                           ["just now", "day ago", "days ago", "hour ago", "hours ago"]):
                        posted_date = parse_naukri_date(txt)
                        if posted_date is not None:
                            break

            if not title or not apply_url:
                continue

            jobs.append({
                "title":           title,
                "company":         company,
                "location":        location,
                "applyUrl":        apply_url,
                "postedDate":      posted_date,
                "description":     None,
                "experienceRange": experience_range,
                "experienceMin":   exp_min,
                "experienceMax":   exp_max,
                "source":          "naukri",
            })

        except Exception as e:
            print(f"[Naukri] Card parse error: {e}")
            continue

    return jobs


async def apply_freshness_filter(page: Page, filter_id: str, filter_label: str):
    try:
        await page.wait_for_selector("#filter-freshness", timeout=8000)
        await page.click("#filter-freshness")
        await asyncio.sleep(1.5)
        print(f"[Naukri] Freshness dropdown opened")
    except Exception as e:
        print(f"[Naukri] Could not open freshness filter: {e}")
        return

    try:
        option = page.locator(
            f"ul[data-filter-id='freshness'] a[data-id='filter-freshness-{filter_id}']"
        ).first
        await option.wait_for(state="visible", timeout=5000)
        await option.click()
        await asyncio.sleep(random.uniform(3, 5))
        print(f"[Naukri] Freshness filter '{filter_label}' applied")
    except Exception as e:
        print(f"[Naukri] Could not select freshness option '{filter_label}': {e}")


async def select_job_type(page: Page):
    try:
        btn = page.locator(".nI-gNb-dropdown, [class*='nI-gNb-Jobs']").first
        await btn.click(timeout=3000, force=True)
        await asyncio.sleep(0.8)

        job_option = page.locator("li:has-text('Job'):not(:has-text('Internship'))").first
        await job_option.click(timeout=3000)
        await asyncio.sleep(0.5)
        print("[Naukri] Job type 'Job' selected")
    except Exception as e:
        print(f"[Naukri] Job type selector skipped: {e}")


async def scrape_pages(page: Page, num_pages: int = 2) -> List[dict]:
    all_jobs = []

    for p_num in range(num_pages):
        page_num = p_num + 1
        print(f"[Naukri] Scraping page {page_num}")

        cards = await extract_cards(page)
        all_jobs.extend(cards)

        if not cards:
            print(f"[Naukri] No cards on page {page_num}, stopping")
            break

        if p_num < num_pages - 1:
            try:
                next_btn = page.locator(
                    "a.styles_btn-secondary__2AsIP:not(.styles_previous__PobAs)"
                ).first
                await next_btn.wait_for(state="visible", timeout=5000)
                await next_btn.scroll_into_view_if_needed()
                await asyncio.sleep(0.5)
                await next_btn.click()
                await asyncio.sleep(random.uniform(3, 5))
                print(f"[Naukri] Navigated to page {page_num + 1}")
            except Exception:
                print(f"[Naukri] Next button not found at page {page_num}, stopping")
                break

    return all_jobs


async def scrape_naukri(keyword: str, location: str = "India") -> List[dict]:
    all_jobs = []

    async with async_playwright() as p:
        context = await create_browser_context(p)
        page = await context.new_page()

        try:
            print(f"[Naukri] Starting | keyword={keyword} | location={location}")

            await page.goto(
                "https://www.naukri.com/",
                wait_until="domcontentloaded",
                timeout=30000
            )
            await asyncio.sleep(random.uniform(3, 5))

            await select_job_type(page)

            # ── Keyword input ─────────────────────────────────────
            keyword_sel = "input[placeholder*='Enter skills']"
            await page.wait_for_selector(keyword_sel, timeout=10000)
            await slow_type(page, keyword_sel, keyword)
            await asyncio.sleep(random.uniform(1, 1.5))

            try:
                await page.wait_for_selector(".suggestor-option, [class*='suggestion']", timeout=2000)
                await page.keyboard.press("Escape")
                await asyncio.sleep(0.5)
            except Exception:
                pass

            # ── Location input ────────────────────────────────────
            location_sel = "input[placeholder*='Enter location']"
            await page.wait_for_selector(location_sel, timeout=5000)
            await page.click(location_sel, click_count=3)
            await asyncio.sleep(0.3)
            await slow_type(page, location_sel, location)
            await asyncio.sleep(random.uniform(1, 1.5))

            try:
                await page.wait_for_selector(".suggestor-option, [class*='suggestion']", timeout=2000)
                await page.keyboard.press("Escape")
                await asyncio.sleep(0.5)
            except Exception:
                pass

            # ── Submit search ─────────────────────────────────────
            await page.keyboard.press("Enter")

            await asyncio.sleep(random.uniform(4, 6))
            print("[Naukri] Search results loaded")

            try:
                await page.click("button:has-text('Got it')", timeout=3000)
                await asyncio.sleep(0.5)
            except Exception:
                pass

            # ── PASS 1: Last 1 day → 2 pages ─────────────────────
            print("[Naukri] PASS 1: Last 1 day")
            try:
                await apply_freshness_filter(page, "1", "Last 1 day")
            except Exception as e:
                print(f"[Naukri] Last 1 day filter error: {e}")

            batch1 = await scrape_pages(page, num_pages=2)
            print(f"[Naukri] PASS 1 done: {len(batch1)} jobs")

            # ── PASS 2: Last 3 days → 4 pages ────────────────────
            print("[Naukri] PASS 2: Last 3 days")
            try:
                await apply_freshness_filter(page, "3", "Last 3 days")
            except Exception as e:
                print(f"[Naukri] Last 3 days filter error: {e}")

            batch2 = await scrape_pages(page, num_pages=4)
            print(f"[Naukri] PASS 2 done: {len(batch2)} jobs")

            # ── Merge + deduplicate ───────────────────────────────
            all_jobs = deduplicate(batch1 + batch2)
            print(f"[Naukri] Total after dedup: {len(all_jobs)} jobs")

        except Exception as e:
            print(f"[Naukri] Scrape failed: {e}")
            import traceback
            traceback.print_exc()

        finally:
            await page.close()
            await context.close()

    return all_jobs


async def run_naukri_scrape(keyword: str, location: str = "India") -> dict:
    """
    Entry point called from main.py router.
    Returns {"jobs": [...]} matching JobExtractionResult shape.
    """
    jobs = await scrape_naukri(keyword=keyword, location=location)
    return {"jobs": jobs}