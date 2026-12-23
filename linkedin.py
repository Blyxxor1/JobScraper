import re
import time
from urllib.parse import urlsplit, urlunsplit

from bs4 import BeautifulSoup
import requests

# Public guest search for Ukraine. Stops on a server rejection or sign-in page.
SEARCH_URL = "https://www.linkedin.com/jobs-guest/jobs/api/seeMoreJobPostings/search"
PAGE_SIZE = 10


def parse_jobs(soup):
    jobs = []
    for card in soup.select(".base-card"):
        link = card.select_one("a.base-card__full-link")
        title = card.select_one(".base-search-card__title")
        if not link or not title:
            continue
        match = re.search(r"jobPosting:(\d+)", card.get("data-entity-urn", ""))
        if not match:
            continue
        company = card.select_one(".base-search-card__subtitle")
        location = card.select_one(".job-search-card__location")
        salary = card.select_one(".job-search-card__salary-info")
        location_text = location.get_text(" ", strip=True) if location else None
        remote = True if re.search(r"\bremote\b|віддален", location_text or "", re.I) else None
        parts = urlsplit(link["href"])
        jobs.append({
            "id": match[1], "source": "linkedin",
            "title": title.get_text(" ", strip=True),
            "company": company.get_text(" ", strip=True) if company else None,
            "location": location_text, "description": None,
            "url": urlunsplit((parts.scheme, parts.netloc, parts.path, "", "")),
            "salary": salary.get_text(" ", strip=True) if salary else None,
            "remote": remote, "experience_years": None, "english_level": None,
            "details": [location_text] if location_text else [],
        })
    return jobs


def scrape_jobs(keyword, max_pages=3):
    jobs = {}
    with requests.Session() as session:
        for page in range(max_pages):
            response = session.get(
                SEARCH_URL,
                params={"keywords": keyword, "location": "Ukraine", "start": page * PAGE_SIZE},
                timeout=(10, 20),
            )
            response.raise_for_status()
            soup = BeautifulSoup(response.content.decode("utf-8"), "html.parser")
            if any(marker in response.url for marker in ("/authwall", "/login", "/checkpoint")):
                raise ValueError("LinkedIn requires authentication")
            page_jobs = parse_jobs(soup)
            if not page_jobs:
                text = soup.get_text(" ", strip=True).casefold()
                if "sign in" in text or "security" in text:
                    raise ValueError("LinkedIn requires access verification")
                break
            new_jobs = {job["id"]: job for job in page_jobs if job["id"] not in jobs}
            if not new_jobs:
                break
            jobs.update(new_jobs)
            if len(page_jobs) < PAGE_SIZE:
                break
            if page + 1 < max_pages:
                time.sleep(1)
    return list(jobs.values())
