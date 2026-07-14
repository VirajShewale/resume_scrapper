import asyncio
import json
from handlers.unstop_handler import scrape_unstop


async def main():
    keyword = "Analyst"
    location = "India"

    print(f"Testing Unstop handler | keyword='{keyword}' | location='{location}'")
    print("=" * 60)

    jobs = await scrape_unstop(
        keyword=keyword,
        location=location,
        include_jobs=True,
        include_hackathons=True,
    )

    print("=" * 60)
    print(f"Total results scraped: {len(jobs)}")
    print()

    if jobs:
        print("Sample (first 3 results):")
        for i, job in enumerate(jobs[:3], 1):
            print(f"\n[{i}] {job['title']}")
            print(f"    Company/Host : {job['company']}")
            print(f"    Location     : {job['location']}")
            print(f"    Posted       : {job['postedDate']}")
            print(f"    Source       : {job['source']}")
            print(f"    URL          : {job['applyUrl']}")
    else:
        print("No results found — check selectors or filter flow (see console logs above).")

    with open("unstop_test_output.json", "w", encoding="utf-8") as f:
        json.dump(jobs, f, indent=2, ensure_ascii=False)
    print(f"\nFull output saved to unstop_test_output.json")


if __name__ == "__main__":
    asyncio.run(main())