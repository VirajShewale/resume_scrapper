"""
Career Site Handler  v2
Single entry point for company career sites. New in v2:

  scrape_workday_all()  — loops ALL Workday tenants in registry concurrently
  scrape_lever_all()    — loops ALL Lever boards in registry concurrently
  (Greenhouse already had this via greenhouse_handler.py)

Execution path for scrape_career_site() (single-company):
  1. resolve_company_config() — registry lookup or URL parse
  2. Route to deterministic scraper:
       greenhouse      → _scrape_greenhouse()   (reuses greenhouse_handler)
       lever           → _scrape_lever()        (JSON API, paginated)
       workday         → _scrape_workday()      (CXS POST, paginated)
       successfactors  → _scrape_successfactors() (sitemap + DOM)
  3. No config resolved → LLM agent fallback (preserves main.py behaviour)
"""

import asyncio
import json
import os
import random
import re
import subprocess
from datetime import date
from typing import List, Optional

import httpx
from patchright.async_api import async_playwright, Page

from utils.browser_factory import create_browser_context
from utils.career_site_registry import (
    resolve_company_config,
    get_all_workday,
    get_all_lever,
    get_all_greenhouse,
)
from utils.job_parser import parse_workday_date, parse_unstop_date, deduplicate


REQUEST_TIMEOUT    = 15.0
LEVER_PAGE_SIZE    = 50
WORKDAY_PAGE_SIZE  = 20
MAX_CONCURRENT     = 5       # semaphore limit for concurrent API calls

WORKDAY_API = (
    "https://{tenant}.{wd_server}.myworkdayjobs.com"
    "/wday/cxs/{tenant}/{site}/jobs"
)
LEVER_API = "https://api.lever.co/v0/postings/{token}"

HTTP_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json",
    "Accept-Language": "en-US,en;q=0.9",
}


# Shared helpers

def _within_days(date_str: Optional[str], max_age_days: int) -> bool:
    if not date_str:
        return True
    try:
        return (date.today() - date.fromisoformat(date_str)).days <= max_age_days
    except ValueError:
        return True


def _keyword_in(text: Optional[str], keyword: str) -> bool:
    return keyword.lower() in (text or "").lower() if keyword else True


def _job(title, company, location, apply_url, posted_date, source) -> dict:
    return {
        "title":           title,
        "company":         company,
        "location":        location,
        "applyUrl":        apply_url,
        "postedDate":      posted_date,
        "description":     None,
        "experienceRange": None,
        "experienceMin":   None,
        "experienceMax":   None,
        "source":          source,
    }


# Lever

async def _scrape_lever_one(
    client: httpx.AsyncClient,
    config: dict,
    keyword: str,
    max_age_days: int,
    semaphore: asyncio.Semaphore,
) -> List[dict]:
    """Scrape one Lever board. Never raises — returns [] on any failure."""
    token = config["token"]
    results = []

    async with semaphore:
        offset = 0
        while True:
            params = {"mode": "json", "limit": LEVER_PAGE_SIZE, "offset": offset}
            try:
                resp = await client.get(
                    LEVER_API.format(token=token),
                    params=params,
                    timeout=REQUEST_TIMEOUT,
                )
            except httpx.RequestError as e:
                print(f"[Lever] '{token}' request error: {e}")
                break

            if resp.status_code == 404:
                print(f"[Lever] '{token}' not found (404) — remove or fix token")
                break
            if resp.status_code != 200:
                print(f"[Lever] '{token}' status {resp.status_code}")
                break

            try:
                batch = resp.json()
            except ValueError:
                break

            if not isinstance(batch, list) or not batch:
                break

            for job in batch:
                title      = job.get("text") or ""
                apply_url  = job.get("hostedUrl") or job.get("applyUrl") or ""
                categories = job.get("categories") or {}
                location   = categories.get("location") or job.get("workplaceType")
                team       = categories.get("team") or ""

                if keyword and not (_keyword_in(title, keyword) or _keyword_in(team, keyword)):
                    continue

                created_at   = job.get("createdAt")
                posted_date  = None
                if created_at:
                    try:
                        from datetime import datetime
                        posted_date = datetime.utcfromtimestamp(
                            int(created_at) / 1000
                        ).date().isoformat()
                    except Exception:
                        pass

                if not _within_days(posted_date, max_age_days):
                    continue
                if not title or not apply_url:
                    continue

                results.append(_job(title, token, location, apply_url, posted_date,
                                    "career_site_lever"))

            offset += len(batch)
            if len(batch) < LEVER_PAGE_SIZE:
                break
            await asyncio.sleep(0.4)

    print(f"[Lever] '{token}': {len(results)} job(s)")
    return results


async def _scrape_lever(config: dict, keyword: str, location: str,
                        max_age_days: int) -> List[dict]:
    """Single-company Lever scrape (used by single-company routing)."""
    sem = asyncio.Semaphore(1)
    async with httpx.AsyncClient(headers=HTTP_HEADERS) as client:
        return await _scrape_lever_one(client, config, keyword, max_age_days, sem)


async def scrape_lever_all(
    keyword: str = "",
    max_age_days: int = 30,
    companies: Optional[List[dict]] = None,
) -> List[dict]:
    """
    Loop ALL Lever boards in the registry concurrently.

    Args:
        keyword:      filter applied client-side to title + team
        max_age_days: discard jobs older than this (None-posted = kept)
        companies:    override registry list (list of config dicts)

    Returns:
        Deduplicated list of job dicts from all Lever boards.
    """
    boards = companies if companies is not None else get_all_lever()
    print(f"[Lever ALL] {len(boards)} board(s) | keyword='{keyword}' "
          f"| max_age_days={max_age_days}")

    sem = asyncio.Semaphore(MAX_CONCURRENT)
    all_jobs: List[dict] = []

    async with httpx.AsyncClient(headers=HTTP_HEADERS) as client:
        tasks = [
            _scrape_lever_one(client, cfg, keyword, max_age_days, sem)
            for cfg in boards
        ]
        results = await asyncio.gather(*tasks)
        for batch in results:
            all_jobs.extend(batch)

    deduped = deduplicate(all_jobs)
    print(f"[Lever ALL] Done: {len(deduped)} job(s) across {len(boards)} board(s)")
    return deduped


# Workday

async def _scrape_workday_one(
    client: httpx.AsyncClient,
    config: dict,
    keyword: str,
    max_age_days: int,
    semaphore: asyncio.Semaphore,
) -> List[dict]:
    """Scrape one Workday tenant. Never raises — returns [] on any failure."""
    tenant    = config["tenant"]
    site      = config["site"]
    wd_server = config.get("wd_server", "wd5")
    api_url   = WORKDAY_API.format(tenant=tenant, wd_server=wd_server, site=site)

    workday_headers = {
        **HTTP_HEADERS,
        "Content-Type": "application/json",
        "Referer": f"https://{tenant}.{wd_server}.myworkdayjobs.com/en-US/{site}",
    }

    results = []

    async with semaphore:
        offset = 0
        while True:
            payload = {
                "appliedFacets": {},
                "limit":         WORKDAY_PAGE_SIZE,
                "offset":        offset,
                "searchText":    keyword,
            }
            try:
                resp = await client.post(
                    api_url, json=payload,
                    headers=workday_headers,
                    timeout=REQUEST_TIMEOUT,
                )
            except httpx.RequestError as e:
                print(f"[Workday] '{tenant}' request error: {e}")
                break

            if resp.status_code in (403, 404):
                print(f"[Workday] '{tenant}' {resp.status_code} — "
                      f"tenant/site/wd_server may be wrong")
                break
            if resp.status_code != 200:
                print(f"[Workday] '{tenant}' status {resp.status_code} at offset {offset}")
                break

            try:
                data = resp.json()
            except ValueError:
                break

            postings = data.get("jobPostings") or data.get("jobs") or []
            total    = data.get("total", 0)

            if not postings:
                break

            for job in postings:
                title        = job.get("title") or ""
                ext_path     = job.get("externalPath") or job.get("path") or ""
                if ext_path and not ext_path.startswith("http"):
                    apply_url = (
                        f"https://{tenant}.{wd_server}.myworkdayjobs.com"
                        f"/en-US/{site}{ext_path}"
                    )
                else:
                    apply_url = ext_path

                location = (
                    job.get("locationsText")
                    or job.get("primaryLocation")
                    or job.get("location")
                    or None
                )
                posted_raw  = (
                    job.get("postedOn") or job.get("startDate")
                    or job.get("updated_at") or None
                )
                posted_date = parse_workday_date(posted_raw)

                if keyword and not _keyword_in(title, keyword):
                    continue
                if not _within_days(posted_date, max_age_days):
                    continue
                if not title or not apply_url:
                    continue

                results.append(_job(title, tenant, location, apply_url,
                                    posted_date, "career_site_workday"))

            offset += len(postings)
            if offset >= total or len(postings) < WORKDAY_PAGE_SIZE:
                break
            await asyncio.sleep(1.0)   # Workday is rate-sensitive

    print(f"[Workday] '{tenant}/{site}': {len(results)} job(s)")
    return results


async def _scrape_workday(config: dict, keyword: str, location: str,
                          max_age_days: int) -> List[dict]:
    """Single-tenant Workday scrape (used by single-company routing)."""
    sem = asyncio.Semaphore(1)
    async with httpx.AsyncClient(headers=HTTP_HEADERS) as client:
        return await _scrape_workday_one(client, config, keyword, max_age_days, sem)


async def scrape_workday_all(
    keyword: str = "",
    max_age_days: int = 30,
    companies: Optional[List[dict]] = None,
) -> List[dict]:
    """
    Loop ALL Workday tenants in the registry concurrently — mirrors
    how scrape_greenhouse() already loops GREENHOUSE_COMPANIES.

    Args:
        keyword:      passed as searchText to each tenant's CXS API
        max_age_days: discard jobs older than this
        companies:    override registry list (list of config dicts)

    Returns:
        Deduplicated list of job dicts from all Workday tenants.
    """
    tenants = companies if companies is not None else get_all_workday()
    print(f"[Workday ALL] {len(tenants)} tenant(s) | keyword='{keyword}' "
          f"| max_age_days={max_age_days}")

    sem = asyncio.Semaphore(MAX_CONCURRENT)
    all_jobs: List[dict] = []

    async with httpx.AsyncClient(headers=HTTP_HEADERS) as client:
        tasks = [
            _scrape_workday_one(client, cfg, keyword, max_age_days, sem)
            for cfg in tenants
        ]
        results = await asyncio.gather(*tasks)
        for batch in results:
            all_jobs.extend(batch)

    deduped = deduplicate(all_jobs)
    print(f"[Workday ALL] Done: {len(deduped)} job(s) across {len(tenants)} tenant(s)")
    return deduped


# Greenhouse (delegate to existing handler)

async def _scrape_greenhouse(config: dict, keyword: str, location: str,
                             max_age_days: int) -> List[dict]:
    from handlers.greenhouse_handler import _fetch_company_jobs
    token = config["token"]
    async with httpx.AsyncClient(headers=HTTP_HEADERS) as client:
        jobs = await _fetch_company_jobs(client, token, keyword, location, max_age_days)
    for job in jobs:
        job["source"] = "career_site_greenhouse"
    return jobs


# SAP

async def _scrape_successfactors(config: dict, keyword: str, location: str,
                                 max_age_days: int) -> List[dict]:
    career_url  = config["career_url"]
    sitemap_url = config.get("sitemap_url")

    if sitemap_url:
        jobs = await _sf_sitemap(sitemap_url, keyword, max_age_days)
        if jobs:
            return jobs

    return await _sf_dom(career_url, keyword, location, max_age_days)


async def _sf_sitemap(sitemap_url: str, keyword: str,
                      max_age_days: int) -> List[dict]:
    import xml.etree.ElementTree as ET
    results = []
    try:
        async with httpx.AsyncClient(headers=HTTP_HEADERS) as client:
            resp = await client.get(sitemap_url, timeout=REQUEST_TIMEOUT)
        if resp.status_code != 200:
            return []
        root = ET.fromstring(resp.text)
        ns   = {"sm": "http://www.sitemaps.org/schemas/sitemap/0.9"}
        urls = root.findall("sm:url", ns) or root.findall("url")

        for url_el in urls:
            def _get(tag):
                el = url_el.find(f"sm:{tag}", ns) or url_el.find(tag)
                return el.text.strip() if el is not None and el.text else None

            loc      = _get("loc")
            title    = _get("title")
            location = _get("location") or _get("loc_country")
            lastmod  = _get("lastmod")

            if not loc or not title:
                continue
            if keyword and not _keyword_in(title, keyword):
                continue

            posted_date = lastmod.split("T")[0] if lastmod and "T" in lastmod else lastmod
            if not _within_days(posted_date, max_age_days):
                continue

            company = None
            m = re.search(r"://([^.]+)\.", loc)
            if m:
                company = m.group(1)

            results.append(_job(title, company or "unknown", location,
                                loc, posted_date, "career_site_successfactors"))
    except Exception as e:
        print(f"[SF] Sitemap parse error: {e}")
    return results


async def _sf_dom(career_url: str, keyword: str, location: str,
                  max_age_days: int) -> List[dict]:
    results = []
    async with async_playwright() as p:
        context = await create_browser_context(p)
        page    = await context.new_page()
        try:
            await page.goto(career_url, wait_until="domcontentloaded", timeout=30000)
            await asyncio.sleep(random.uniform(3, 5))

            for sel in ["button:has-text('Accept')", "#onetrust-accept-btn-handler"]:
                try:
                    await page.click(sel, timeout=2000)
                    await asyncio.sleep(0.5)
                    break
                except Exception:
                    continue

            for sel in [
                "input[placeholder*='Search']",
                "input[aria-label*='Search']",
                "input[type='search']",
                "#searchKeywords",
            ]:
                try:
                    await page.wait_for_selector(sel, timeout=5000)
                    await page.fill(sel, "")
                    await page.type(sel, keyword, delay=80)
                    await asyncio.sleep(1)
                    await page.keyboard.press("Enter")
                    await asyncio.sleep(random.uniform(3, 5))
                    break
                except Exception:
                    continue

            prev = 0
            for _ in range(15):
                await page.evaluate("window.scrollBy(0, 600)")
                await asyncio.sleep(0.8)
                cards = await page.query_selector_all(
                    "[class*='jobResult'],[class*='job-card'],[class*='JobCard'],li[class*='job']"
                )
                if len(cards) == prev:
                    break
                prev = len(cards)

            for card in (cards or []):
                try:
                    title_el = (
                        await card.query_selector("h2") or
                        await card.query_selector("[class*='title']") or
                        await card.query_selector("a")
                    )
                    title = (await title_el.inner_text()).strip() if title_el else None

                    link_el   = await card.query_selector("a")
                    apply_url = await link_el.get_attribute("href") if link_el else None
                    if apply_url and apply_url.startswith("/"):
                        base = re.match(r"https?://[^/]+", career_url)
                        apply_url = (base.group(0) + apply_url) if base else apply_url

                    loc_el    = await card.query_selector("[class*='location']")
                    job_loc   = (await loc_el.inner_text()).strip() if loc_el else None

                    date_el     = await card.query_selector("[class*='date'],time")
                    posted_date = None
                    if date_el:
                        posted_date = parse_unstop_date(
                            (await date_el.inner_text()).strip()
                        )

                    if not title or not apply_url:
                        continue
                    if not _within_days(posted_date, max_age_days):
                        continue

                    m = re.search(r"://([^.]+)\.", career_url)
                    results.append(_job(title, m.group(1) if m else "unknown",
                                        job_loc, apply_url, posted_date,
                                        "career_site_successfactors"))
                except Exception as e:
                    print(f"[SF] Card error: {e}")
                    continue

        except Exception as e:
            print(f"[SF] DOM scrape failed: {e}")
            import traceback; traceback.print_exc()
        finally:
            await page.close()
            await context.close()

    return results


# LLM fallback (preserves main.py logic exactly)

async def _llm_fallback(company_name, career_url, keyword, location) -> List[dict]:
    from langchain_openai import ChatOpenAI
    from browser_use import Agent, Browser, BrowserConfig

    print(f"[CareerSite] LLM fallback for '{company_name or career_url}'")
    mistral_key = os.environ.get("MISTRAL_API_KEY")
    if not mistral_key:
        print("[CareerSite] MISTRAL_API_KEY not set")
        return []

    os.environ["OPENAI_API_KEY"] = mistral_key
    today_str = date.today().isoformat()
    task = (
        f"Go to {career_url or f'careers page for {company_name}'}.\n"
        f"Search for '{keyword}' jobs in '{location}'.\n"
        f"Extract: title, company, location, applyUrl, postedDate (YYYY-MM-DD, today={today_str}).\n"
        f"Output ONLY raw JSON: {{\"jobs\": [...]}}"
    )

    browser = chrome = None
    try:
        chrome = subprocess.Popen([
            r"C:\Program Files\Google\Chrome\Application\chrome.exe",
            "--remote-debugging-port=9222",
            r"--user-data-dir=C:\ChromeBot",
        ])
        await asyncio.sleep(3)
        browser = Browser(config=BrowserConfig(cdp_url="http://localhost:9222", keep_alive=True))
        llm     = ChatOpenAI(base_url="https://api.mistral.ai/v1", api_key=mistral_key,
                             model="mistral-large-latest")
        result  = await Agent(task=task, llm=llm, browser=browser, max_failures=3).run()
        text    = result.final_result()
        if text:
            cleaned = text.replace("```json", "").replace("```", "").strip()
            try:
                return json.loads(cleaned).get("jobs", [])
            except json.JSONDecodeError:
                pass
    except Exception as e:
        print(f"[CareerSite] LLM fallback error: {e}")
    finally:
        if browser:
            try: await browser.close()
            except Exception: pass
        if chrome:
            try: chrome.terminate()
            except Exception: pass
    return []


# Single-company router

async def scrape_career_site(
    company_name: Optional[str] = None,
    career_url:   Optional[str] = None,
    keyword:      str = "software engineer",
    location:     str = "India",
    max_age_days: int = 7,
) -> List[dict]:
    """
    Route a single company to its ATS scraper.
    Falls back to LLM agent if no ATS config is resolved.
    """
    config = resolve_company_config(company_name, career_url)

    if config is None:
        jobs = await _llm_fallback(company_name, career_url, keyword, location)
        return deduplicate(jobs)

    ats = config.get("ats")
    print(f"[CareerSite] '{company_name or career_url}' → ATS={ats}")

    if ats == "greenhouse":
        jobs = await _scrape_greenhouse(config, keyword, location, max_age_days)
    elif ats == "lever":
        jobs = await _scrape_lever(config, keyword, location, max_age_days)
    elif ats == "workday":
        jobs = await _scrape_workday(config, keyword, location, max_age_days)
    elif ats == "successfactors":
        jobs = await _scrape_successfactors(config, keyword, location, max_age_days)
    else:
        jobs = await _llm_fallback(company_name, career_url, keyword, location)

    result = deduplicate(jobs)
    print(f"[CareerSite] Final: {len(result)} job(s)")
    return result


async def run_career_site_scrape(
    company_name: Optional[str] = None,
    career_url:   Optional[str] = None,
    keyword:      str = "software engineer",
    location:     str = "India",
) -> dict:
    """Entry point for main.py router — returns {\"jobs\": [...]}."""
    jobs = await scrape_career_site(
        company_name=company_name,
        career_url=career_url,
        keyword=keyword,
        location=location,
    )
    return {"jobs": jobs}