"""
Career Site Registry  v2
Maps known companies to their ATS platform and exact tenant/token/config.

Supported ATS types:
  "greenhouse"      → boards-api.greenhouse.io       (no auth, JSON)
  "lever"           → api.lever.co/v0/postings        (no auth, JSON)
  "workday"         → {tenant}.wd*.myworkdayjobs.com  (no auth, POST JSON)
  "successfactors"  → DOM scrape via patchright        (no public API)

HOW TO VERIFY A WORKDAY URL BEFORE ADDING:
  1. Visit the company careers page — it will redirect to myworkdayjobs.com
  2. Read the URL:
       https://{tenant}.{wd_server}.myworkdayjobs.com/en-US/{site}/...
  3. Extract tenant, wd_server (wd1/wd3/wd5/wd12/wd504...), site
  All entries below were taken directly from confirmed real job-listing URLs.

HOW TO VERIFY LEVER / GREENHOUSE:
  Lever:      curl https://api.lever.co/v0/postings/{token}?mode=json | head -c 500
  Greenhouse: curl "https://boards-api.greenhouse.io/v1/boards/{token}/jobs" | head -c 500

BATCH HELPERS (used by scrape_workday_all / scrape_lever_all):
  get_all_workday()     → list of all workday config dicts
  get_all_lever()       → list of all lever config dicts
  get_all_greenhouse()  → list of all greenhouse config dicts
"""

from typing import Optional

CAREER_SITE_REGISTRY: dict[str, dict] = {

    # LEVER 
    "mistral": {
        "ats": "lever",
        "token": "mistral",
        "career_url": "https://jobs.lever.co/mistral",
    },
    "mistral ai": {
        "ats": "lever",
        "token": "mistral",
        "career_url": "https://jobs.lever.co/mistral",
    },
    "scale ai": {
        "ats": "lever",
        "token": "scaleai",
        "career_url": "https://jobs.lever.co/scaleai",
    },
    "airtable": {
        "ats": "lever",
        "token": "airtable",
        "career_url": "https://jobs.lever.co/airtable",
    },
    "canva": {
        "ats": "lever",
        "token": "canva",
        "career_url": "https://jobs.lever.co/canva",
    },
    "deel": {
        "ats": "lever",
        "token": "deel",
        "career_url": "https://jobs.lever.co/deel",
    },
    "netlify": {
        "ats": "lever",
        "token": "netlify",
        "career_url": "https://jobs.lever.co/netlify",
    },
    "dbt labs": {
        "ats": "lever",
        "token": "dbtlabs",
        "career_url": "https://jobs.lever.co/dbtlabs",
    },
    "browserstack": {
        "ats": "lever",
        "token": "browserstack",
        "career_url": "https://jobs.lever.co/browserstack",
    },

    # GREENHOUSE
    # Verified: curl "https://boards-api.greenhouse.io/v1/boards/{token}/jobs"
    "stripe": {
        "ats": "greenhouse",
        "token": "stripe",
        "career_url": "https://boards.greenhouse.io/stripe",
    },
    "airbnb": {
        "ats": "greenhouse",
        "token": "airbnb",
        "career_url": "https://boards.greenhouse.io/airbnb",
    },
    "coinbase": {
        "ats": "greenhouse",
        "token": "coinbase",
        "career_url": "https://boards.greenhouse.io/coinbase",
    },
    "reddit": {
        "ats": "greenhouse",
        "token": "reddit",
        "career_url": "https://boards.greenhouse.io/reddit",
    },
    "notion": {
        "ats": "greenhouse",
        "token": "notion",
        "career_url": "https://job-boards.greenhouse.io/notion",
    },
    "databricks": {
        "ats": "greenhouse",
        "token": "databricks",
        "career_url": "https://boards.greenhouse.io/databricks",
    },
    "figma": {
        "ats": "greenhouse",
        "token": "figma",
        "career_url": "https://boards.greenhouse.io/figma",
    },
    "hubspot": {
        "ats": "greenhouse",
        "token": "hubspot",
        "career_url": "https://boards.greenhouse.io/hubspot",
    },
    "doordash": {
        "ats": "greenhouse",
        "token": "doordash",
        "career_url": "https://boards.greenhouse.io/doordash",
    },
    "pinterest": {
        "ats": "greenhouse",
        "token": "pinterest",
        "career_url": "https://boards.greenhouse.io/pinterest",
    },

    # WORKDAY
    # ALL entries verified from actual job URLs in search results (July 2026).
    # Pattern: https://{tenant}.{wd_server}.myworkdayjobs.com/en-US/{site}/job/...

    "salesforce": {
        "ats": "workday",
        "tenant": "salesforce",
        "wd_server": "wd12",
        "site": "External_Career_Site",
        "career_url": "https://salesforce.wd12.myworkdayjobs.com/en-US/External_Career_Site",
    },
    "nvidia": {
        "ats": "workday",
        "tenant": "nvidia",
        "wd_server": "wd5",
        "site": "NVIDIAExternalCareerSite",
        "career_url": "https://nvidia.wd5.myworkdayjobs.com/en-US/NVIDIAExternalCareerSite",
    },
    "cisco": {
        "ats": "workday",
        "tenant": "cisco",
        "wd_server": "wd5",
        "site": "Cisco_Careers",
        "career_url": "https://cisco.wd5.myworkdayjobs.com/en-US/Cisco_Careers",
    },
    "adobe": {
        "ats": "workday",
        "tenant": "adobe",
        "wd_server": "wd5",
        "site": "external_experienced_professionals",
        "career_url": "https://adobe.wd5.myworkdayjobs.com/en-US/external_experienced_professionals",
    },
    "uber": {
        "ats": "workday",
        "tenant": "uber",
        "wd_server": "wd5",
        "site": "External_Career_Site",
        "career_url": "https://uber.wd5.myworkdayjobs.com/en-US/External_Career_Site",
    },
    "servicenow": {
        "ats": "workday",
        "tenant": "servicenow",
        "wd_server": "wd5",
        "site": "External",
        "career_url": "https://servicenow.wd5.myworkdayjobs.com/en-US/External",
    },
    "oracle": {
        "ats": "workday",
        "tenant": "oracle",
        "wd_server": "wd5",
        "site": "jobsearch",
        "career_url": "https://oracle.wd5.myworkdayjobs.com/en-US/jobsearch",
    },
    "workday": {
        "ats": "workday",
        "tenant": "workday",
        "wd_server": "wd5",
        "site": "Workday",
        "career_url": "https://workday.wd5.myworkdayjobs.com/en-US/Workday",
    },
    "paypal": {
        "ats": "workday",
        "tenant": "paypal",
        "wd_server": "wd1",
        "site": "jobs",
        "career_url": "https://paypal.wd1.myworkdayjobs.com/jobs",
    },

    #  Consulting / Professional Services 
    "pwc": {
        "ats": "workday",
        "tenant": "pwc",
        "wd_server": "wd3",
        "site": "Global_Experienced_Careers",
        "career_url": "https://pwc.wd3.myworkdayjobs.com/en-US/Global_Experienced_Careers",
    },
    "pricewaterhousecoopers": {
        "ats": "workday",
        "tenant": "pwc",
        "wd_server": "wd3",
        "site": "Global_Experienced_Careers",
        "career_url": "https://pwc.wd3.myworkdayjobs.com/en-US/Global_Experienced_Careers",
    },

    # Retail / E-commerce
    "walmart": {
        "ats": "workday",
        "tenant": "walmart",
        "wd_server": "wd504",
        "site": "WalmartExternal",
        "career_url": "https://walmart.wd504.myworkdayjobs.com/WalmartExternal",
    },

    # SAP SUCCESSFACTORS
    # No public API — patchright DOM scrape + optional sitemal.xml
    "sap": {
        "ats": "successfactors",
        "career_url": "https://jobs.sap.com/",
        "sitemap_url": "https://jobs.sap.com/sitemal.xml",
    },
    "siemens": {
        "ats": "successfactors",
        "career_url": "https://jobs.siemens.com/jobs",
        "sitemap_url": "https://jobs.siemens.com/sitemal.xml",
    },
    "accenture": {
        "ats": "successfactors",
        "career_url": "https://www.accenture.com/in-en/careers/jobsearch",
        "sitemap_url": None,
    },
    "ibm": {
        "ats": "successfactors",
        "career_url": "https://www.ibm.com/in-en/employment/",
        "sitemap_url": None,
    },
    "deloitte": {
        "ats": "successfactors",
        "career_url": "https://apply.deloitte.com/careers/SearchJobs",
        "sitemap_url": None,
    },
}


# Single-company lookup

def lookup_company(company_name: str) -> Optional[dict]:
    """Case-insensitive registry lookup. Returns config dict or None."""
    return CAREER_SITE_REGISTRY.get(company_name.strip().lower())


# Batch helpers (NEW — used by scrape_*_all functions)

def get_all_workday() -> list[dict]:
    """
    Return all Workday configs from the registry as a list.
    Each dict includes 'tenant', 'wd_server', 'site', 'career_url', 'ats'.
    Used by scrape_workday_all() to loop all tenants concurrently.
    """
    seen_tenants = set()
    result = []
    for config in CAREER_SITE_REGISTRY.values():
        if config.get("ats") != "workday":
            continue
        tenant = config.get("tenant")
        if tenant and tenant not in seen_tenants:
            seen_tenants.add(tenant)
            result.append(config)
    return result


def get_all_lever() -> list[dict]:
    """
    Return all Lever configs from the registry (deduplicated by token).
    Used by scrape_lever_all() to loop all boards concurrently.
    """
    seen_tokens = set()
    result = []
    for config in CAREER_SITE_REGISTRY.values():
        if config.get("ats") != "lever":
            continue
        token = config.get("token")
        if token and token not in seen_tokens:
            seen_tokens.add(token)
            result.append(config)
    return result


def get_all_greenhouse() -> list[dict]:
    """
    Return all Greenhouse configs from the registry (deduplicated by token).
    Used by scrape_greenhouse_all() (already implemented in greenhouse_handler.py).
    """
    seen_tokens = set()
    result = []
    for config in CAREER_SITE_REGISTRY.values():
        if config.get("ats") != "greenhouse":
            continue
        token = config.get("token")
        if token and token not in seen_tokens:
            seen_tokens.add(token)
            result.append(config)
    return result


# URL auto-detection (used when company not in registry)

def detect_ats_from_url(career_url: str) -> Optional[str]:
    url = career_url.lower()
    if "myworkdayjobs.com" in url:
        return "workday"
    if "jobs.lever.co" in url or "lever.co" in url:
        return "lever"
    if "boards.greenhouse.io" in url or "job-boards.greenhouse.io" in url:
        return "greenhouse"
    if "successfactors" in url or "jobs.hr.cloud.sap" in url:
        return "successfactors"
    return None


def parse_workday_url(career_url: str) -> Optional[dict]:
    import re
    pattern = r"https?://([^.]+)\.(wd\d+)\.myworkdayjobs\.com(?:/[^/]+)?/([^/?#]+)"
    match = re.search(pattern, career_url)
    if not match:
        return None
    return {
        "ats": "workday",
        "tenant": match.group(1),
        "wd_server": match.group(2),
        "site": match.group(3),
        "career_url": career_url,
    }


def parse_lever_url(career_url: str) -> Optional[dict]:
    import re
    match = re.search(r"jobs\.lever\.co/([^/?#]+)", career_url)
    if not match:
        return None
    return {"ats": "lever", "token": match.group(1), "career_url": career_url}


def parse_greenhouse_url(career_url: str) -> Optional[dict]:
    import re
    match = re.search(r"(?:boards|job-boards)\.greenhouse\.io/([^/?#]+)", career_url)
    if not match:
        return None
    return {"ats": "greenhouse", "token": match.group(1), "career_url": career_url}


def resolve_company_config(
    company_name: Optional[str],
    career_url: Optional[str],
) -> Optional[dict]:
    """
    Master resolver.
      1. Registry lookup by company name
      2. ATS detection + config parse from career_url
      3. None → caller falls back to LLM agent
    """
    if company_name:
        config = lookup_company(company_name)
        if config:
            return config

    if career_url:
        ats_type = detect_ats_from_url(career_url)
        if ats_type == "workday":
            return parse_workday_url(career_url)
        if ats_type == "lever":
            return parse_lever_url(career_url)
        if ats_type == "greenhouse":
            return parse_greenhouse_url(career_url)
        if ats_type == "successfactors":
            return {"ats": "successfactors", "career_url": career_url, "sitemap_url": None}

    return None