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


def parse_indeed_date(text: str) -> str | None:
    if not text:
        return None
    text = text.lower().strip()
    today = date.today()

    if any(k in text for k in ["just posted", "today", "just now"]):
        return today.isoformat()
    if "hour" in text:
        return today.isoformat()
    if "day" in text:
        digits = "".join(c for c in text if c.isdigit())
        if digits:
            days = int(digits)
            if days > 14:
                return None
            return (today - timedelta(days=days)).isoformat()
    if "month" in text:
        return None
    return None


async def scroll_page(page: Page, max_scrolls: int = 20):
    prev_count = 0
    stable_rounds = 0

    for i in range(max_scrolls):
        await page.evaluate("window.scrollBy(0, 400)")
        await asyncio.sleep(random.uniform(0.6, 1.0))

        cards = await page.query_selector_all("div.job_seen_beacon")
        if not cards:
            cards = await page.query_selector_all("[data-jk]")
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

    cards = await page.query_selector_all("div.job_seen_beacon")
    if not cards:
        cards = await page.query_selector_all("[data-jk]")

    print(f"[Indeed] Extracting {len(cards)} cards")

    for card in cards:
        try:
            # ── Title + URL ──────────────────────────────────────
            title_el = (
                await card.query_selector("h2.jobTitle a") or
                await card.query_selector("a.jcs-JobTitle") or
                await card.query_selector("a[data-jk]") or
                await card.query_selector("h2 a")
            )
            title = (await title_el.inner_text()).strip() if title_el else None

            href = await title_el.get_attribute("href") if title_el else None
            if href and not href.startswith("http"):
                href = "https://in.indeed.com" + href
            apply_url = href

            # ── Company ──────────────────────────────────────────
            company_el = (
                await card.query_selector("[data-testid='company-name']") or
                await card.query_selector("span.companyName") or
                await card.query_selector(".css-1h7lukg")
            )
            company = (await company_el.inner_text()).strip() if company_el else None

            # ── Location ─────────────────────────────────────────
            location_el = (
                await card.query_selector("[data-testid='text-location']") or
                await card.query_selector("div.companyLocation") or
                await card.query_selector(".css-1restlb")
            )
            location = (await location_el.inner_text()).strip() if location_el else None

            # ── Posted Date ──────────────────────────────────────
            posted_date = None

            date_el = (
                await card.query_selector("[data-testid='myJobsStateDate']") or
                await card.query_selector("span.date") or
                await card.query_selector(".css-qvloho") or
                await card.query_selector("[class*='date']")
            )
            if date_el:
                date_text = (await date_el.inner_text()).strip()
                posted_date = parse_indeed_date(date_text)

            if not posted_date:
                spans = await card.query_selector_all("span")
                for span in spans:
                    txt = (await span.inner_text()).strip()
                    if any(k in txt.lower() for k in
                           ["just posted", "today", "ago", "hour", "day", "month"]):
                        posted_date = parse_indeed_date(txt)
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
                "experienceRange": None,
                "experienceMin":   None,
                "experienceMax":   None,
                "source":          "indeed",
            })

        except Exception as e:
            print(f"[Indeed] Card parse error: {e}")
            continue

    return jobs


async def apply_date_filter(page: Page, filter_label: str):
    """
    Confirmed DOM:
      - Filter button : #fromAge_filter_button
      - Options       : ul[role='listbox'] li[role='option']
      - Reset button  : button.css-18o9vrq
      - Update button : button.css-17qy6hn (sibling of Reset)
    """
    # ── Step 1: Open dropdown ─────────────────────────────────────────────
    try:
        await page.wait_for_selector("#fromAge_filter_button", timeout=8000)
        await page.click("#fromAge_filter_button")
        await asyncio.sleep(1.5)
        print(f"[Indeed] Date posted dropdown opened")
    except Exception as e:
        print(f"[Indeed] Could not open date filter button: {e}")
        return

    # ── Step 2: Click matching li[role='option'] ──────────────────────────
    try:
        option = page.locator(
            f"ul[role='listbox'] li[role='option']:has-text('{filter_label}')"
        ).first
        await option.wait_for(state="visible", timeout=5000)
        await option.click()
        await asyncio.sleep(0.8)
        print(f"[Indeed] Selected option '{filter_label}'")
    except Exception as e:
        print(f"[Indeed] Could not select option '{filter_label}': {e}")
        await page.keyboard.press("Escape")
        return

    # ── Step 3: Click Update ──────────────────────────────────────────────
    try:
        update_btn = page.locator("button.css-17qy6hn:has-text('Update')").first
        await update_btn.wait_for(state="visible", timeout=5000)
        await update_btn.click()
        await asyncio.sleep(random.uniform(3, 5))
        print(f"[Indeed] Filter '{filter_label}' applied via Update button")
        return
    except Exception:
        pass

    # Fallback: JS click on next sibling of Reset
    try:
        await page.evaluate("""
            () => {
                const reset = document.querySelector('button.css-18o9vrq');
                if (reset) {
                    const next = reset.nextElementSibling;
                    if (next && next.tagName === 'BUTTON') next.click();
                }
            }
        """)
        await asyncio.sleep(random.uniform(3, 5))
        print(f"[Indeed] Filter '{filter_label}' applied via Reset-sibling JS click")
    except Exception as e:
        print(f"[Indeed] Could not click Update button: {e}")


async def scrape_pages(page: Page, num_pages: int = 2) -> List[dict]:
    """
    Scrapes `num_pages` pages of Indeed results using confirmed pagination DOM:
      - Current page : a[data-testid='pagination-page-current']
      - Next page    : a[data-testid='pagination-page-next']
      - Page N       : a[data-testid='pagination-page-{n}']
    """
    all_jobs = []

    for p_num in range(num_pages):
        page_num = p_num + 1
        print(f"[Indeed] Scraping page {page_num}")

        cards = await extract_cards(page)
        all_jobs.extend(cards)

        if not cards:
            print(f"[Indeed] No cards on page {page_num}, stopping")
            break

        if p_num < num_pages - 1:
            try:
                next_btn = page.locator("a[data-testid='pagination-page-next']").first
                await next_btn.wait_for(state="visible", timeout=5000)
                await next_btn.scroll_into_view_if_needed()
                await asyncio.sleep(0.5)
                await next_btn.click()
                await asyncio.sleep(random.uniform(3, 5))
                print(f"[Indeed] Navigated to page {page_num + 1}")
            except Exception:
                print(f"[Indeed] Next page button not found at page {page_num}, stopping")
                break

    return all_jobs


async def scrape_indeed(keyword: str, location: str = "India") -> List[dict]:
    all_jobs = []

    async with async_playwright() as p:
        context = await create_browser_context(p)
        page = await context.new_page()

        try:
            print(f"[Indeed] Starting | keyword={keyword} | location={location}")

            await page.goto(
                "https://in.indeed.com",
                wait_until="domcontentloaded",
                timeout=30000
            )
            await asyncio.sleep(random.uniform(2, 3))

            # ── Enter keyword ─────────────────────────────────────
            keyword_sel = "input[name='q'], input#text-input-what"
            await page.wait_for_selector(keyword_sel, timeout=10000)
            await slow_type(page, keyword_sel, keyword)
            await asyncio.sleep(random.uniform(1, 1.5))

            # ── Enter location ────────────────────────────────────
            location_sel = "input[name='l'], input#text-input-where"
            await page.wait_for_selector(location_sel, timeout=5000)
            await page.click(location_sel, click_count=3)
            await asyncio.sleep(0.3)
            await slow_type(page, location_sel, location)
            await asyncio.sleep(random.uniform(1, 1.5))

            try:
                await page.wait_for_selector("[role='option']", timeout=3000)
                await page.click("[role='option']:first-child")
                await asyncio.sleep(0.5)
            except Exception:
                pass

            # ── Submit search ─────────────────────────────────────
            try:
                await page.click("button[type='submit']", timeout=3000)
            except Exception:
                await page.keyboard.press("Enter")

            await asyncio.sleep(random.uniform(4, 6))
            print("[Indeed] Search results loaded")

            # ── PASS 1: Last 24 hours → 2 pages ──────────────────
            print("[Indeed] PASS 1: Last 24 hours")
            try:
                await apply_date_filter(page, "Last 24 hours")
            except Exception as e:
                print(f"[Indeed] 24hr filter error: {e}")

            batch1 = await scrape_pages(page, num_pages=2)
            print(f"[Indeed] PASS 1 done: {len(batch1)} jobs")

            # ── PASS 2: Last 3 days → 4 pages ────────────────────
            print("[Indeed] PASS 2: Last 3 days")
            try:
                await apply_date_filter(page, "Last 3 days")
            except Exception as e:
                print(f"[Indeed] 3-day filter error: {e}")

            batch2 = await scrape_pages(page, num_pages=4)
            print(f"[Indeed] PASS 2 done: {len(batch2)} jobs")

            # ── Merge + deduplicate ───────────────────────────────
            all_jobs = deduplicate(batch1 + batch2)
            print(f"[Indeed] Total after dedup: {len(all_jobs)} jobs")

        except Exception as e:
            print(f"[Indeed] Scrape failed: {e}")
            import traceback
            traceback.print_exc()

        finally:
            await page.close()
            await context.close()

    return all_jobs


async def run_indeed_scrape(keyword: str, location: str = "India") -> dict:
    """
    Entry point called from main.py router.
    Returns {"jobs": [...]} matching JobExtractionResult shape.
    """
    jobs = await scrape_indeed(keyword=keyword, location=location)
    return {"jobs": jobs}