from patchright.async_api import async_playwright, BrowserContext

CHROME_PROFILE = r"C:\ChromeBot"

async def create_browser_context(playwright) -> BrowserContext:
    context = await playwright.chromium.launch_persistent_context(
        user_data_dir=CHROME_PROFILE,
        headless=False,
        channel="chrome",
        args=[
            "--start-maximized",
            "--disable-blink-features=AutomationControlled",
        ],
        viewport={"width": 1366, "height": 768},
        locale="en-US",
        timezone_id="Asia/Kolkata",
    )
    return context