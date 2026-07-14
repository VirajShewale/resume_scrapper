from fastapi import FastAPI
from pydantic import BaseModel
from typing import List, Optional
from browser_use import Agent, Browser, BrowserConfig
from langchain_openai import ChatOpenAI
import asyncio
import os
import json
import subprocess
from datetime import date
from dotenv import load_dotenv
from contextlib import asynccontextmanager

from handlers.linkedin_handler import run_linkedin_scrape   # ← new
from handlers.indeed_handler import run_indeed_scrape
load_dotenv()

mistral_key = os.environ.get("MISTRAL_API_KEY")
if not mistral_key:
    raise ValueError("CRITICAL ERROR: MISTRAL_API_KEY is missing!")
os.environ["OPENAI_API_KEY"] = mistral_key

request_lock = asyncio.Lock()

SEARCH_KEYWORDS = [
    "java", "microservices", "java developer",
    "devops", "software engineer", "site reliability engineer"
]

@asynccontextmanager
async def lifespan(app: FastAPI):
    print("FastAPI ready. LinkedIn now handled by deterministic patchright scraper.")
    yield

app = FastAPI(lifespan=lifespan)

llm = ChatOpenAI(
    base_url="https://api.mistral.ai/v1",
    api_key=mistral_key,
    model="mistral-large-latest"
)

class JobPosting(BaseModel):
    title: str
    company: str
    location: Optional[str] = None
    applyUrl: str
    postedDate: Optional[str] = None
    description: Optional[str] = None
    experienceRange: Optional[str] = None
    experienceMin: Optional[int] = None
    experienceMax: Optional[int] = None
    source: Optional[str] = None

class JobExtractionResult(BaseModel):
    jobs: List[JobPosting]

class ScrapeRequest(BaseModel):
    companyName: Optional[str] = None
    careerUrl: Optional[str] = None
    location: str
    mode: str
    keyword: Optional[str] = None


def build_career_site_instruction(company_name, career_url, location, today_str):
    keywords_str = ", ".join(f'"{k}"' for k in SEARCH_KEYWORDS)
    return (
        f"You are a job scraping agent scraping ONLY the career site.\n\n"
        f"=== TAB MANAGEMENT ===\n"
        f"If clicking any button opens a new tab, SWITCH TO THAT NEW TAB immediately.\n\n"
        f"=== TASK: CAREER SITE ===\n"
        f"Go to {career_url} — careers page for {company_name}.\n"
        f"1. Dismiss cookie banners.\n"
        f"2. MANDATORY: Apply India location filter before any search. "
        f"   Type or select 'India'/'{location}'. Verify it is applied. "
        f"   If no filter exists, append 'India' to every keyword.\n"
        f"3. Search keywords one by one: {keywords_str}\n"
        f"   FIRST PAGE ONLY per keyword. Never paginate.\n"
        f"   Re-verify India filter after each search.\n"
        f"4. Per job card extract: title, location, applyUrl (full href)\n"
        f"   SKIP jobs not in India or Indian cities.\n"
        f"   postedDate: shown on card only, convert to YYYY-MM-DD (today={today_str}), else null.\n"
        f"   experienceRange/Min/Max: shown on card only, else null.\n"
        f"   source: 'career_site', company: '{company_name}'\n"
        f"Final check: remove non-India jobs.\n"
        f"Output ONLY raw JSON:\n"
        f"{{\"jobs\": [{{\"title\": \"...\", \"company\": \"{company_name}\", \"location\": \"...\", "
        f"\"applyUrl\": \"...\", \"postedDate\": null, \"description\": null, "
        f"\"experienceRange\": null, \"experienceMin\": null, \"experienceMax\": null, \"source\": \"career_site\"}}]}}"
    )


def build_unstop_instruction(company_name, keyword, location, today_str):
    search_query = f"{company_name} {keyword}" if company_name else keyword
    company_check = (
        f"Prefer jobs/opportunities from '{company_name}'. "
        f"If none found for '{company_name}', show all relevant results for the keyword."
    ) if company_name else "Show all relevant results."
    return (
        f"You are a job scraping agent scraping ONLY Unstop.\n\n"
        f"=== TASK: UNSTOP — TWO PASSES ===\n"
        f"Go to https://unstop.com/jobs\n"
        f"1. In the search box type '{search_query}'.\n"
        f"2. If a location filter is available, set it to '{location}' or 'India'.\n"
        f"3. Press search or enter to load initial results.\n\n"
        f"=== PASS 1: LAST 24 HOURS ===\n"
        f"4. APPLY DATE FILTER: Look for 'Posted On', 'Date', etc. Select 'Last 24 hours' or 'Today'.\n"
        f"5. MANDATORY RECHECK: Check the search box. If it no longer says '{search_query}', re-enter it.\n"
        f"6. Wait for results to load.\n"
        f"7. {company_check}\n"
        f"8. FIRST PAGE ONLY — do not paginate.\n"
        f"9. Per visible job card extract: title, location, applyUrl (full href)\n"
        f"   postedDate: convert relative dates using today={today_str} to YYYY-MM-DD.\n"
        f"   If postedDate is older than 1 day from {today_str}, SKIP that job.\n"
        f"   source: 'unstop', company: as shown on card\n"
        f"   Store these as BATCH_1.\n\n"
        f"=== PASS 2: PAST WEEK ===\n"
        f"10. Change the date filter to 'Last 7 days' or 'This Week'.\n"
        f"11. MANDATORY RECHECK: Check the search box. If it no longer says '{search_query}', re-enter it.\n"
        f"12. Wait for results to load.\n"
        f"13. {company_check}\n"
        f"14. FIRST PAGE ONLY — do not paginate.\n"
        f"15. Per visible job card extract: title, location, applyUrl (full href)\n"
        f"   postedDate: convert relative dates using today={today_str} to YYYY-MM-DD.\n"
        f"   If postedDate is older than 7 days from {today_str}, SKIP that job.\n"
        f"   source: 'unstop', company: as shown on card\n"
        f"   Store these as BATCH_2.\n\n"
        f"=== COMBINE & DEDUPLICATE ===\n"
        f"16. Merge BATCH_1 and BATCH_2. Remove duplicates by applyUrl.\n\n"
        f"Output ONLY raw JSON:\n"
        f"{{\"jobs\": [{{\"title\": \"...\", \"company\": \"...\", \"location\": \"...\", "
        f"\"applyUrl\": \"...\", \"postedDate\": null, \"description\": null, "
        f"\"experienceRange\": null, \"experienceMin\": null, \"experienceMax\": null, \"source\": \"unstop\"}}]}}"
    )


@app.post("/api/scrape-jobs", response_model=JobExtractionResult)
async def scrape_jobs(req: ScrapeRequest):
    async with request_lock:
        today_str = date.today().isoformat()
        print(f"[{req.mode.upper()}] Scraping: {req.companyName or 'keyword-only'} | Keyword: {req.keyword}")

        # ── LinkedIn: deterministic patchright handler, no browser-use ─────
        if req.mode == "linkedin":
            keyword = req.keyword or "software engineer"
            if req.companyName:
                keyword = f"{req.companyName} {keyword}"
            return await run_linkedin_scrape(keyword=keyword, location=req.location)

        # ── Indeed: deterministic patchright handler ───────────────────────────
        if req.mode == "indeed":
            keyword = req.keyword or "software engineer"
            if req.companyName:
                keyword = f"{req.companyName} {keyword}"
            return await run_indeed_scrape(keyword=keyword, location=req.location)

        # ── Everything else: browser-use agent ────────────────────────────
        if req.mode == "career_site":
            task_instruction = build_career_site_instruction(
                req.companyName, req.careerUrl, req.location, today_str)
        elif req.mode == "unstop":
            task_instruction = build_unstop_instruction(
                req.companyName, req.keyword or "software engineer", req.location, today_str)
        else:
            return {"jobs": []}

        browser = None
        chrome_process = None
        try:
            print("Launching native Chrome with persistent profile...")
            chrome_cmd = [
                r"C:\Program Files\Google\Chrome\Application\chrome.exe",
                r"--remote-debugging-port=9222",
                r"--user-data-dir=C:\ChromeBot"
            ]
            chrome_process = subprocess.Popen(chrome_cmd)
            await asyncio.sleep(3)

            browser = Browser(
                config=BrowserConfig(
                    cdp_url="http://localhost:9222",
                    keep_alive=True,
                )
            )

            agent = Agent(
                task=task_instruction,
                llm=llm,
                browser=browser,
                max_failures=3,
            )

            result = await agent.run()
            final_text = result.final_result()

            if final_text:
                cleaned_text = final_text.replace('```json', '').replace('```', '').strip()
                try:
                    return json.loads(cleaned_text)
                except json.JSONDecodeError:
                    last_jobs_end = cleaned_text.rfind('"source"')
                    if last_jobs_end != -1:
                        truncated = cleaned_text[:last_jobs_end]
                        last_brace = truncated.rfind('}')
                        if last_brace != -1:
                            repaired = truncated[:last_brace+1] + "]}"
                            try:
                                return json.loads(repaired)
                            except Exception:
                                pass

            return {"jobs": []}

        except Exception as e:
            print(f"Agent FAILED [{req.mode}] for {req.companyName}: {str(e)}")
            return {"jobs": []}

        finally:
            if browser:
                try:
                    await browser.close()
                except Exception:
                    pass
            if chrome_process:
                try:
                    chrome_process.terminate()
                except Exception:
                    pass