import asyncio
from handlers.linkedin_handler import scrape_linkedin

async def main():
    jobs = await scrape_linkedin(keyword="java developer", location="India")
    print(f"\nTotal jobs: {len(jobs)}")
    for j in jobs[:3]:
        print(j)

asyncio.run(main())