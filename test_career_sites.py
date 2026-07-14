"""
test_career_sites.py  v2
========================
Tests both single-company routing and the new multi-company batch modes.

Sections:
  A. Routing smoke tests     — instant, no network
  B. Single-company scrapes  — Mistral (Lever), Salesforce (Workday), Stripe (GH)
  C. Workday ALL             — all registry tenants for one keyword
  D. Lever ALL               — all registry boards for one keyword
  (SAP SuccessFactors opt-in via RUN_SAP=1)

Run:
    python test_career_sites.py               # skips SAP + batch modes
    BATCH=1 python test_career_sites.py       # includes Workday ALL + Lever ALL
    RUN_SAP=1 python test_career_sites.py     # includes SAP DOM scrape
    BATCH=1 RUN_SAP=1 python test_career_sites.py  # everything
"""

import asyncio
import json
import os
from handlers.career_site_handler import (
    scrape_career_site,
    scrape_workday_all,
    scrape_lever_all,
)
from utils.career_site_registry import (
    resolve_company_config,
    get_all_workday,
    get_all_lever,
    get_all_greenhouse,
)


# Printer

def print_jobs(jobs: list, label: str):
    print(f"\n{'=' * 60}")
    print(f"  {label}")
    print(f"  Total: {len(jobs)} job(s)")
    print(f"{'=' * 60}")
    if not jobs:
        print("  No jobs — see logs above.")
        return
    for i, job in enumerate(jobs[:3], 1):
        print(f"\n  [{i}] {job['title']}")
        print(f"      Company  : {job['company']}")
        print(f"      Location : {job['location']}")
        print(f"      Posted   : {job['postedDate']}")
        print(f"      Source   : {job['source']}")
        print(f"      URL      : {job['applyUrl']}")
    if len(jobs) > 3:
        print(f"\n  ... and {len(jobs) - 3} more (see JSON output)")


# A: Routing smoke tests

def section_a():
    print("\n[A] Routing Smoke Tests")
    cases = [
        ("mistral",     None,                                                    "lever"),
        ("nvidia",      None,                                                    "workday"),
        ("salesforce",  None,                                                    "workday"),
        ("walmart",     None,                                                    "workday"),
        ("pwc",         None,                                                    "workday"),
        ("cisco",       None,                                                    "workday"),
        ("paypal",      None,                                                    "workday"),
        ("stripe",      None,                                                    "greenhouse"),
        ("notion",      None,                                                    "greenhouse"),
        ("sap",         None,                                                    "successfactors"),
        (None, "https://jobs.lever.co/canva",                                    "lever"),
        (None, "https://nvidia.wd5.myworkdayjobs.com/en-US/NVIDIAExternalCareerSite", "workday"),
        (None, "https://walmart.wd504.myworkdayjobs.com/WalmartExternal",        "workday"),
        (None, "https://boards.greenhouse.io/hubspot",                           "greenhouse"),
    ]

    ok_count = 0
    for company, url, expected in cases:
        config = resolve_company_config(company, url)
        ats    = config.get("ats") if config else None
        ok     = ats == expected
        if ok:
            ok_count += 1
        label = f"'{company}'" if company else f"'{url}'"
        print(f"  {'✓' if ok else '✗'} {label} → {ats} (expected: {expected})")

    print(f"\n  {ok_count}/{len(cases)} routing tests passed.")

    # Registry summary
    wd = get_all_workday()
    lv = get_all_lever()
    gh = get_all_greenhouse()
    print(f"\n  Registry: {len(wd)} Workday tenant(s), "
          f"{len(lv)} Lever board(s), {len(gh)} Greenhouse board(s)")
    return ok_count == len(cases)


# B: Single-company live scrapes

SINGLE_SCENARIOS = [
    {
        "label":        "Lever — Canva",
        "company_name": "canva",
        "career_url":   None,
        "keyword":      "engineer",
        "location":     "India",
        "max_age_days": 30,
    },
    {
        "label":        "Workday — Salesforce",
        "company_name": "salesforce",
        "career_url":   None,
        "keyword":      "software engineer",
        "location":     "India",
        "max_age_days": 30,
    },
    {
        "label":        "Greenhouse (URL auto-detect) — Stripe",
        "company_name": None,
        "career_url":   "https://boards.greenhouse.io/stripe",
        "keyword":      "engineer",
        "location":     "India",
        "max_age_days": 30,
    },
    {
        "label":        "Workday — NVIDIA",
        "company_name": "nvidia",
        "career_url":   None,
        "keyword":      "software engineer",
        "location":     "India",
        "max_age_days": 30,
    },
    {
        "label":        "SAP SuccessFactors — SAP (opens Chrome)",
        "company_name": "sap",
        "career_url":   None,
        "keyword":      "developer",
        "location":     "India",
        "max_age_days": 14,
    },
]


async def section_b(run_sap: bool) -> dict:
    print("\n[B] Single-Company Live Scrapes")
    results = {}
    scenarios = [
        s for s in SINGLE_SCENARIOS
        if not (s["label"].startswith("SAP") and not run_sap)
    ]
    if not run_sap:
        print("  ℹ  SAP skipped (set RUN_SAP=1 to include)")

    for s in scenarios:
        print(f"\n{'─' * 60}\n  Running: {s['label']}\n{'─' * 60}")
        try:
            jobs = await scrape_career_site(
                company_name=s.get("company_name"),
                career_url=s.get("career_url"),
                keyword=s["keyword"],
                location=s["location"],
                max_age_days=s["max_age_days"],
            )
        except Exception as e:
            print(f"  ✗ Exception: {e}")
            import traceback; traceback.print_exc()
            jobs = []
        print_jobs(jobs, s["label"])
        results[s["label"]] = jobs

    return results


# C: Workday ALL

async def section_c() -> list:
    print("\n[C] Workday ALL — all registry tenants")
    tenants = get_all_workday()
    print(f"  Tenants: {[t['tenant'] for t in tenants]}")
    jobs = await scrape_workday_all(keyword="software engineer", max_age_days=30)
    print_jobs(jobs, f"Workday ALL ({len(tenants)} tenants)")
    return jobs


# D: Lever ALL

async def section_d() -> list:
    print("\n[D] Lever ALL — all registry boards")
    boards = get_all_lever()
    print(f"  Boards: {[b['token'] for b in boards]}")
    jobs = await scrape_lever_all(keyword="engineer", max_age_days=60)
    print_jobs(jobs, f"Lever ALL ({len(boards)} boards)")
    return jobs


# Main

async def main():
    run_sap  = os.environ.get("RUN_SAP",  "0") == "1"
    run_batch = os.environ.get("BATCH",   "0") == "1"

    print("Career Site Handler v2 — Full Test Suite")
    print("=" * 60)

    # A: routing (always runs)
    routing_ok = section_a()
    if not routing_ok:
        print("\n⚠  Fix routing failures before live scrapes.")
        return

    all_results: dict[str, list] = {}

    # B: single-company (always runs)
    single = await section_b(run_sap)
    all_results.update(single)

    # C + D: batch modes (opt-in)
    if run_batch:
        wd_jobs = await section_c()
        all_results["Workday ALL"] = wd_jobs

        lv_jobs = await section_d()
        all_results["Lever ALL"] = lv_jobs
    else:
        print("\n  ℹ  Batch modes skipped (set BATCH=1 to run Workday ALL + Lever ALL)")

    # Save output
    combined = [job for jobs in all_results.values() for job in jobs]
    output_path = "career_sites_test_output.json"
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(combined, f, indent=2, ensure_ascii=False)

    print(f"\n{'=' * 60}")
    print(f"Done. {len(combined)} total job(s) → {output_path}")
    print("=" * 60)
    print("\nPer-scenario breakdown:")
    for label, jobs in all_results.items():
        status = "✓" if jobs else "○"
        print(f"  {status} {label}: {len(jobs)} job(s)")


if __name__ == "__main__":
    asyncio.run(main())