"""
Maintained list of Greenhouse job board tokens.

Each entry is the company's Greenhouse board token — the slug that appears
in their job board URL:
    https://boards.greenhouse.io/{token}
    https://job-boards.greenhouse.io/{token}

To find a new company's token:
    1. Search "site:boards.greenhouse.io <company name>" or
       "site:job-boards.greenhouse.io <company name>"
    2. The token is the path segment right after the domain.

This list is intentionally a plain Python list (not hardcoded inside the
handler) so it can be extended, swapped for a DB-backed list, or generated
dynamically (e.g. via a discovery script) later without touching handler
logic.
"""

GREENHOUSE_COMPANIES = [
    "stripe",
    "airbnb",
    "robinhood",
    "doordash",
    "coinbase",
    "asana",
    "discord",
    "figma",
    "notion",
    "databricks",
    "gitlab",
    "cloudflare",
    "snowflake",
    "confluent",
    "grammarly",
    "instacart",
    "lyft",
    "pinterest",
    "reddit",
    "samsara",
]