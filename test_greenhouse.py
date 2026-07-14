import asyncio
import json
from handlers.greenhouse_handler import scrape_greenhouse


async def main():
    keyword = "Data Science"
    location = "India"

    print(f"Testing Greenhouse handler | keyword='{keyword}' | location='{location}'")
    print("=" * 60)

    jobs = await scrape_greenhouse(keyword=keyword, location=location, max_age_days=7)

    print("=" * 60)
    print(f"Total jobs scraped: {len(jobs)}")
    print()

    if jobs:
        print("Sample (first 3 jobs):")
        for i, job in enumerate(jobs[:3], 1):
            print(f"\n[{i}] {job['title']}")
            print(f"    Company    : {job['company']}")
            print(f"    Location   : {job['location']}")
            print(f"    Posted     : {job['postedDate']}")
            print(f"    URL        : {job['applyUrl']}")
    else:
        print("No jobs found — check keyword, company token list, or network access.")

    with open("greenhouse_test_output.json", "w", encoding="utf-8") as f:
        json.dump(jobs, f, indent=2, ensure_ascii=False)
    print(f"\nFull output saved to greenhouse_test_output.json")


if __name__ == "__main__":
    asyncio.run(main())