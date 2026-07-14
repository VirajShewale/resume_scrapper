# linkedin_handler.py
import asyncio
import random
from typing import List
from patchright.async_api import async_playwright, Page
from utils.browser_factory import create_browser_context
from utils.job_parser import parse_linkedin_date, deduplicate


async def slow_type(page: Page, selector: str, text: str):
    await page.click(selector)
    await page.fill(selector, "")
    await asyncio.sleep(0.3)
    await page.type(selector, text, delay=random.randint(60, 130))


async def scroll_until_loaded(page: Page, max_rounds: int = 20):
    """
    Scrolls the job-list panel incrementally (like a human) so LinkedIn's
    IntersectionObserver fires for every card batch. Jumping to scrollHeight
    in one shot skips intermediate sentinels and misses cards.
    """
    panel = await page.evaluate_handle("""
        () => {
            const card = document.querySelector('.job-card-container');
            if (!card) return null;
            let el = card.parentElement;
            while (el) {
                const st = getComputedStyle(el);
                if ((st.overflowY === 'auto' || st.overflowY === 'scroll')
                        && el.scrollHeight > el.clientHeight + 10) {
                    return el;
                }
                el = el.parentElement;
            }
            return null;
        }
    """)

    if not panel or await panel.evaluate("el => el === null"):
        print("  [scroll] panel not found, skipping")
        return

    prev_count = 0
    stable_rounds = 0
    scroll_pos = 0

    for round_num in range(max_rounds):
        # Scroll down by one card-height chunk (~300px) — slow enough
        # for LinkedIn's observer to fire and inject the next batch
        scroll_pos += 300
        await panel.evaluate(f"el => el.scrollTo({{top: {scroll_pos}, behavior: 'smooth'}})")
        await asyncio.sleep(random.uniform(0.6, 1.0))

        cards = await page.query_selector_all(".job-card-container")
        current_count = len(cards)

        # Only log when count changes to keep output clean
        if current_count != prev_count:
            print(f"  [scroll] round {round_num + 1}: {current_count} cards (+{current_count - prev_count})")

        # Check if we've hit the bottom of the panel
        at_bottom = await panel.evaluate(
            "el => el.scrollTop + el.clientHeight >= el.scrollHeight - 50"
        )

        if at_bottom:
            # Wait a beat for any final batch to render, then confirm stable
            await asyncio.sleep(1.5)
            cards = await page.query_selector_all(".job-card-container")
            final_count = len(cards)
            if final_count != current_count:
                print(f"  [scroll] late load: {final_count} cards")
            print(f"  [scroll] reached bottom at {final_count} cards")
            break

        if current_count == prev_count:
            stable_rounds += 1
            # Don't stop early just because count is stable mid-scroll —
            # more cards may appear as we scroll further down
            if stable_rounds >= 5:
                print(f"  [scroll] stable for 5 rounds at {current_count}, done")
                break
        else:
            stable_rounds = 0

        prev_count = current_count


async def extract_cards(page: Page) -> List[dict]:
    jobs = []

    # Run scroll loop first so all cards are in DOM
    await scroll_until_loaded(page)

    cards = await page.query_selector_all(".job-card-container")
    if not cards:
        cards = await page.query_selector_all("[data-job-id]")

    print(f"[LinkedIn] Extracting {len(cards)} cards")

    for card in cards:
        try:
            # ── Title + URL ──────────────────────────────────────
            title_el = (
                await card.query_selector(".job-card-list__title--link") or
                await card.query_selector("a.job-card-list__title") or
                await card.query_selector("a[data-control-name='jobcard_title']") or
                await card.query_selector("a[href*='/jobs/view/']")
            )
            title = (await title_el.inner_text()).strip().split("\n")[0] if title_el else None
            apply_url = await title_el.get_attribute("href") if title_el else None
            if apply_url and not apply_url.startswith("http"):
                apply_url = "https://www.linkedin.com" + apply_url
            if apply_url and "?" in apply_url:
                apply_url = apply_url.split("?")[0]

            # ── Company ──────────────────────────────────────────
            company_el = (
                await card.query_selector(".artdeco-entity-lockup__subtitle span") or
                await card.query_selector(".job-card-container__primary-description")
            )
            company = (await company_el.inner_text()).strip() if company_el else None

            # ── Location ─────────────────────────────────────────
            location_el = (
                await card.query_selector(".artdeco-entity-lockup__caption span") or
                await card.query_selector(".job-card-container__metadata-item")
            )
            location = (await location_el.inner_text()).strip() if location_el else None

            # ── Posted Date ──────────────────────────────────────
            # LinkedIn on public/unauthenticated pages uses a <time> tag.
            # On the logged-in feed it uses a plain <span> with relative
            # text like "2 days ago" inside .job-card-container__listed-status
            # or .job-card-list__footer-wrapper. We try every known pattern.
            posted_date = None

            # 1) <time datetime="..."> — present on some page variants
            time_el = await card.query_selector("time")
            if time_el:
                dt_attr = await time_el.get_attribute("datetime")
                if dt_attr:
                    posted_date = dt_attr[:10]           # "2025-06-12T..." → "2025-06-12"
                else:
                    posted_date = parse_linkedin_date(await time_el.inner_text())

            # 2) Known span selectors that carry relative date text
            if not posted_date:
                date_selectors = [
                    ".job-card-container__listed-status",
                    ".job-card-list__footer-wrapper li",
                    ".artdeco-entity-lockup__metadata li",
                    ".job-card-container__footer-item",
                    "li.job-card-container__footer-item",
                ]
                for sel in date_selectors:
                    el = await card.query_selector(sel)
                    if el:
                        txt = (await el.inner_text()).strip()
                        if any(k in txt.lower() for k in
                               ["ago", "hour", "day", "week", "month", "just now", "minute"]):
                            posted_date = parse_linkedin_date(txt)
                            break

            # 3) Brute-force: walk every span looking for relative-date text
            if not posted_date:
                spans = await card.query_selector_all("span")
                for span in spans:
                    txt = (await span.inner_text()).strip()
                    if any(k in txt.lower() for k in
                           ["ago", "hour", "day", "week", "month", "just now", "minute"]):
                        posted_date = parse_linkedin_date(txt)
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
                "experienceRange": None,
                "experienceMin":   None,
                "experienceMax":   None,
                "source":          "linkedin",
            })

        except Exception as e:
            print(f"[LinkedIn] Card parse error: {e}")
            continue

    return jobs


async def apply_date_filter(page: Page, filter_text: str):
    try:
        await page.wait_for_selector(
            "button[aria-label*='Date posted']",
            timeout=8000
        )
        await page.click("button[aria-label*='Date posted']")
    except:
        for pill_text in ["Date posted", "Past 24 hours", "Past week", "Past month"]:
            try:
                btn = page.locator(f"button:has-text('{pill_text}')").first
                if await btn.is_visible(timeout=2000):
                    await btn.click()
                    break
            except:
                continue

    await asyncio.sleep(1.5)

    await page.wait_for_selector(f"label:has-text('{filter_text}')", timeout=5000)
    await page.click(f"label:has-text('{filter_text}')")
    await asyncio.sleep(1.5)

    await page.wait_for_selector(
        "button[aria-label*='Apply current filter']",
        timeout=5000
    )
    await page.click("button[aria-label*='Apply current filter']")
    await asyncio.sleep(random.uniform(4, 6))
    print(f"[LinkedIn] Filter '{filter_text}' applied")


async def scrape_pages(page: Page, pages: int = 2) -> List[dict]:
    all_jobs = []

    for p_num in range(pages):
        page_num = p_num + 1
        print(f"[LinkedIn] Scraping page {page_num}")

        cards = await extract_cards(page)     # scroll happens inside extract_cards
        all_jobs.extend(cards)

        if len(cards) == 0:
            print(f"[LinkedIn] No cards on page {page_num}, stopping")
            break

        if p_num < pages - 1:
            try:
                next_page_num = page_num + 1
                next_btn = page.locator(f"button[aria-label='Page {next_page_num}']")
                await next_btn.wait_for(timeout=5000)
                await next_btn.scroll_into_view_if_needed()
                await asyncio.sleep(0.5)
                await next_btn.click()
                await asyncio.sleep(random.uniform(3, 5))
            except:
                print(f"[LinkedIn] Page {next_page_num} button not found, stopping")
                break

    return all_jobs


async def scrape_linkedin(keyword: str, location: str = "India") -> List[dict]:
    all_jobs = []

    async with async_playwright() as p:
        context = await create_browser_context(p)
        page = await context.new_page()

        try:
            print(f"[LinkedIn] Starting | keyword={keyword} | location={location}")

            await page.goto(
                "https://www.linkedin.com/jobs/search/",
                wait_until="domcontentloaded",
                timeout=30000
            )
            await asyncio.sleep(random.uniform(2, 3))

            keyword_sel = "[aria-label='Search by title, skill, or company']"
            await page.wait_for_selector(keyword_sel, timeout=10000)
            await slow_type(page, keyword_sel, keyword)
            await asyncio.sleep(random.uniform(1.5, 2))

            location_sel = "[aria-label='City, state, or zip code']"
            await page.wait_for_selector(location_sel, timeout=5000)
            await page.click(location_sel, click_count=3)
            await asyncio.sleep(0.3)
            await slow_type(page, location_sel, location)
            await asyncio.sleep(random.uniform(1, 1.5))

            try:
                await page.wait_for_selector("[role='option']", timeout=4000)
                await page.click("[role='option']:first-child")
                await asyncio.sleep(1)
            except:
                print("[LinkedIn] No location suggestion, pressing Enter")
                await page.keyboard.press("Enter")

            try:
                await page.click("button.jobs-search-box__submit-button", timeout=3000)
            except:
                await page.keyboard.press("Enter")

            await asyncio.sleep(random.uniform(4, 6))
            print("[LinkedIn] Search results loaded")

            # ── PASS 1: Past 24 hours → 2 pages ──────────────────
            print("[LinkedIn] PASS 1: Past 24 hours")
            try:
                await apply_date_filter(page, "Past 24 hours")
            except Exception as e:
                print(f"[LinkedIn] 24hr filter error: {e}")

            batch1 = await scrape_pages(page, pages=2)
            print(f"[LinkedIn] PASS 1 done: {len(batch1)} jobs")

            # ── PASS 2: Past week → 4 pages ──────────────────────
            print("[LinkedIn] PASS 2: Past week")
            try:
                await apply_date_filter(page, "Past week")
            except Exception as e:
                print(f"[LinkedIn] Week filter error: {e}")

            batch2 = await scrape_pages(page, pages=4)
            print(f"[LinkedIn] PASS 2 done: {len(batch2)} jobs")

            # ── Merge + deduplicate ───────────────────────────────
            all_jobs = deduplicate(batch1 + batch2)
            print(f"[LinkedIn] Total after dedup: {len(all_jobs)} jobs")

        except Exception as e:
            print(f"[LinkedIn] Scrape failed: {e}")
            import traceback
            traceback.print_exc()

        finally:
            await page.close()
            await context.close()

    return all_jobs

async def run_linkedin_scrape(keyword: str, location: str = "India") -> dict:
    """
    Entry point called from main.py router.
    Returns {"jobs": [...]} matching JobExtractionResult shape.
    """
    jobs = await scrape_linkedin(keyword=keyword, location=location)
    return {"jobs": jobs}