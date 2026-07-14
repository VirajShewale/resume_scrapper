"""
Greenhouse handler.

Unlike Naukri/LinkedIn/Indeed, Greenhouse has NO centralized "search all
companies" page. Each company hosts its own isolated job board at:
    https://boards.greenhouse.io/{token}
    https://job-boards.greenhouse.io/{token}

However, Greenhouse exposes a PUBLIC, NO-AUTH JSON API per company board:
    GET https://boards-api.greenhouse.io/v1/boards/{token}/jobs?content=true

"""

import asyncio
import httpx
from datetime import date, timedelta
from typing import List, Optional

from utils.job_parser import parse_greenhouse_date, deduplicate
from utils.greenhouse_companies import GREENHOUSE_COMPANIES

GREENHOUSE_API_BASE = "https://boards-api.greenhouse.io/v1/boards/{token}/jobs"
REQUEST_TIMEOUT = 15.0
MAX_CONCURRENT_REQUESTS = 5  # don't consider all the companies at once


def _keyword_matches(job: dict, keyword: str) -> bool:
    """Case-insensitive keyword match against job title (and content if present)."""
    if not keyword:
        return True
    keyword_lower = keyword.lower().strip()
    title = (job.get("title") or "").lower()
    content = (job.get("content") or "").lower()
    return keyword_lower in title or keyword_lower in content


def _location_matches(job: dict, location: Optional[str]) -> bool:
    """
    Loose, case-insensitive location match. Empty/None location = no filter.

    NOTE: when location == "India", we deliberately do NOT filter strictly,
    since many global companies list jobs as "Remote" or under specific
    Indian city names without ever literally saying "India". Strict
    filtering here would silently drop valid results. Pass a specific
    city (e.g. "Bangalore") for a real filter.
    """
    if not location or location.strip().lower() == "india":
        return True

    job_location = (job.get("location", {}) or {}).get("name", "") or ""
    return location.strip().lower() in job_location.lower()


async def _fetch_company_jobs(
    client: httpx.AsyncClient,
    token: str,
    keyword: str,
    location: Optional[str],
    max_age_days: Optional[int],
) -> List[dict]:
    """Fetch + filter jobs for a single company token. Never raises — returns [] on any failure."""
    url = GREENHOUSE_API_BASE.format(token=token)
    params = {"content": "true"}

    try:
        response = await client.get(url, params=params, timeout=REQUEST_TIMEOUT)
    except httpx.RequestError as e:
        print(f"[Greenhouse] '{token}': request failed ({e})")
        return []

    if response.status_code == 404:
        print(f"[Greenhouse] '{token}': board not found (404) — check token spelling")
        return []
    if response.status_code != 200:
        print(f"[Greenhouse] '{token}': unexpected status {response.status_code}")
        return []

    try:
        data = response.json()
    except ValueError:
        print(f"[Greenhouse] '{token}': invalid JSON response")
        return []

    raw_jobs = data.get("jobs", [])
    results = []

    today = date.today()

    for job in raw_jobs:
        if not _keyword_matches(job, keyword):
            continue
        if not _location_matches(job, location):
            continue

        posted_date = parse_greenhouse_date(job.get("updated_at"))

        if max_age_days is not None and posted_date:
            try:
                posted_dt = date.fromisoformat(posted_date)
                age_days = (today - posted_dt).days
                if age_days > max_age_days:
                    continue
            except ValueError:
                pass  # if we can't parse it, don't drop it just because of that

        location_name = (job.get("location", {}) or {}).get("name")

        results.append({
            "title":           job.get("title"),
            "company":         token,
            "location":        location_name,
            "applyUrl":        job.get("absolute_url"),
            "postedDate":      posted_date,
            "description":     None,  # intentionally not storing full HTML content
            "experienceRange": None,
            "experienceMin":   None,
            "experienceMax":   None,
            "source":          "greenhouse",
        })

    print(f"[Greenhouse] '{token}': {len(results)} matching job(s) out of {len(raw_jobs)} total")
    return results


async def scrape_greenhouse(
    keyword: str,
    location: str = "India",
    max_age_days: Optional[int] = 7,
    companies: Optional[List[str]] = None,
) -> List[dict]:
    """
    Search for `keyword` across all maintained Greenhouse company boards.

    Args:
        keyword: search term matched against job title/content (case-insensitive)
        location: loose location filter (matched against job's location name)
        max_age_days: only keep jobs posted within this many days (None = no limit)
        companies: override the default maintained list (utils/greenhouse_companies.py)

    Returns:
        Deduplicated list of job dicts.
    """
    token_list = companies if companies is not None else GREENHOUSE_COMPANIES
    print(f"[Greenhouse] Starting | keyword='{keyword}' | location='{location}' "
          f"| companies={len(token_list)} | max_age_days={max_age_days}")

    all_jobs: List[dict] = []
    semaphore = asyncio.Semaphore(MAX_CONCURRENT_REQUESTS)

    async with httpx.AsyncClient(headers={"User-Agent": "Mozilla/5.0 (resume-scraper-service)"}) as client:

        async def bound_fetch(token: str):
            async with semaphore:
                return await _fetch_company_jobs(client, token, keyword, location, max_age_days)

        tasks = [bound_fetch(token) for token in token_list]
        results_per_company = await asyncio.gather(*tasks)

        for company_jobs in results_per_company:
            all_jobs.extend(company_jobs)

    deduped = deduplicate(all_jobs)
    print(f"[Greenhouse] Total after dedup: {len(deduped)} jobs "
          f"(from {len(all_jobs)} pre-dedup)")
    return deduped


async def run_greenhouse_scrape(keyword: str, location: str = "India") -> dict:
    """
    Entry point called from main.py router.
    Returns {"jobs": [...]} matching JobExtractionResult shape.
    """
    jobs = await scrape_greenhouse(keyword=keyword, location=location)
    return {"jobs": jobs}