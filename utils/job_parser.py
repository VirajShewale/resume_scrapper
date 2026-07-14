# from datetime import date, timedelta
# from datetime import datetime, timedelta
# import re
# from typing import Optional

# def parse_linkedin_date(text: str) -> str | None:
#     """
#     Converts LinkedIn relative date strings to ISO date strings.
#     Handles: "2 days ago", "3 hours ago", "1 week ago",
#              "Posted 2 days ago", "Reposted 1 week ago",
#              "Just now", "1 month ago"
#     Returns: "YYYY-MM-DD" or None
#     """
#     if not text:
#         return None

#     text = text.lower().strip()
#     now = datetime.utcnow()

#     if "just now" in text or "minute" in text:
#         return now.strftime("%Y-%m-%d")

#     match = re.search(r"(\d+)\s+(hour|day|week|month)", text)
#     if not match:
#         return None

#     value = int(match.group(1))
#     unit  = match.group(2)

#     if unit == "hour":
#         delta = timedelta(hours=value)
#     elif unit == "day":
#         delta = timedelta(days=value)
#     elif unit == "week":
#         delta = timedelta(weeks=value)
#     elif unit == "month":
#         delta = timedelta(days=value * 30)
#     else:
#         return None

#     return (now - delta).strftime("%Y-%m-%d")

from datetime import date, timedelta
from datetime import datetime, timedelta
import re
from typing import Optional


def parse_linkedin_date(text: str) -> str | None:
    """
    Converts LinkedIn relative date strings to ISO date strings.
    Handles: "2 days ago", "3 hours ago", "1 week ago",
             "Posted 2 days ago", "Reposted 1 week ago",
             "Just now", "1 month ago"
    Returns: "YYYY-MM-DD" or None
    """
    if not text:
        return None

    text = text.lower().strip()
    now = datetime.utcnow()

    if "just now" in text or "minute" in text:
        return now.strftime("%Y-%m-%d")

    match = re.search(r"(\d+)\s+(hour|day|week|month)", text)
    if not match:
        return None

    value = int(match.group(1))
    unit  = match.group(2)

    if unit == "hour":
        delta = timedelta(hours=value)
    elif unit == "day":
        delta = timedelta(days=value)
    elif unit == "week":
        delta = timedelta(weeks=value)
    elif unit == "month":
        delta = timedelta(days=value * 30)
    else:
        return None

    return (now - delta).strftime("%Y-%m-%d")


def parse_unstop_date(text: str) -> str | None:
    """
    Converts Unstop relative/absolute date strings to ISO date strings.
    Handles: "Just now", "2 hours ago", "3 days ago", "1 week ago",
             "Posted today", "Posted on 12 Jun 2026", "12 Jun 2026"
    Returns: "YYYY-MM-DD" or None
    """
    if not text:
        return None

    raw = text.strip()
    text = raw.lower()
    today = date.today()

    if any(k in text for k in ["just now", "today", "few seconds", "minute"]):
        return today.isoformat()

    match = re.search(r"(\d+)\s*\+?\s*(hour|day|week|month)", text)
    if match:
        value = int(match.group(1))
        unit = match.group(2)

        if unit == "hour":
            return today.isoformat()
        if unit == "day":
            if value > 30:
                return None
            return (today - timedelta(days=value)).isoformat()
        if unit == "week":
            if value > 4:
                return None
            return (today - timedelta(weeks=value)).isoformat()
        if unit == "month":
            return None

    # Try absolute date formats like "12 Jun 2026" / "12 June 2026" / "Jun 12, 2026"
    date_formats = ["%d %b %Y", "%d %B %Y", "%b %d, %Y", "%B %d, %Y", "%Y-%m-%d"]
    for fmt in date_formats:
        try:
            parsed = datetime.strptime(raw, fmt).date()
            return parsed.isoformat()
        except ValueError:
            continue

    return None


def parse_greenhouse_date(updated_at: str) -> str | None:
    """
    Converts Greenhouse's ISO 8601 'updated_at' timestamp
    (e.g. "2016-01-14T10:55:28-05:00") into a plain "YYYY-MM-DD" string.
    Returns None if parsing fails or input is empty.
    """
    if not updated_at:
        return None

    try:
        # fromisoformat handles the "+HH:MM" / "-HH:MM" offset format directly
        # in Python 3.11+. For broader compatibility, strip a trailing 'Z' too.
        cleaned = updated_at.replace("Z", "+00:00")
        parsed = datetime.fromisoformat(cleaned)
        return parsed.date().isoformat()
    except ValueError:
        # Fallback: just grab the date portion before "T"
        if "T" in updated_at:
            return updated_at.split("T")[0]
        return None

def parse_workday_date(date_str: str) -> str | None:
    """
    Converts Workday API date strings to ISO date strings.
    Workday's CXS API returns dates in various formats:
      - ISO 8601: "2024-03-15T00:00:00.000Z"
      - Short ISO:  "2024-03-15"
      - Epoch ms:   1710460800000  (as string or int)
    Returns: "YYYY-MM-DD" or None
    """
    if not date_str:
        return None
 
    # Handle epoch milliseconds (int or numeric string)
    try:
        epoch_ms = int(str(date_str))
        parsed = datetime.utcfromtimestamp(epoch_ms / 1000)
        return parsed.date().isoformat()
    except (ValueError, TypeError, OSError):
        pass
 
    # Handle ISO 8601 with optional timezone / milliseconds
    try:
        cleaned = str(date_str).replace("Z", "+00:00")
        parsed = datetime.fromisoformat(cleaned)
        return parsed.date().isoformat()
    except ValueError:
        pass
 
    # Fallback: grab the date portion before "T" or space
    s = str(date_str).strip()
    for sep in ("T", " "):
        if sep in s:
            candidate = s.split(sep)[0]
            try:
                datetime.strptime(candidate, "%Y-%m-%d")
                return candidate
            except ValueError:
                pass
 
    return None


def deduplicate(jobs: list) -> list:
    seen = set()
    result = []
    for job in jobs:
        url = job.get("applyUrl", "")
        if url and url not in seen:
            seen.add(url)
            result.append(job)
    return result
