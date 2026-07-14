import asyncio
import json
from handlers.indeed_handler import scrape_indeed


async def main():
    keyword = "software engineer"
    location = "India"

    print(f"Testing Indeed handler | keyword='{keyword}' | location='{location}'")
    print("=" * 60)

    jobs = await scrape_indeed(keyword=keyword, location=location)

    print("=" * 60)
    print(f"Total jobs scraped: {len(jobs)}")
    print()

    if jobs:
        print("Sample (first 3 jobs):")
        for i, job in enumerate(jobs[:3], 1):
            print(f"\n[{i}] {job['title']}")
            print(f"    Company  : {job['company']}")
            print(f"    Location : {job['location']}")
            print(f"    Posted   : {job['postedDate']}")
            print(f"    URL      : {job['applyUrl']}")
    else:
        print("No jobs found — check selectors or filter flow.")

    # Dump full output to file for inspection
    with open("indeed_test_output.json", "w", encoding="utf-8") as f:
        json.dump(jobs, f, indent=2, ensure_ascii=False)
    print(f"\nFull output saved to indeed_test_output.json")


if __name__ == "__main__":
    asyncio.run(main())