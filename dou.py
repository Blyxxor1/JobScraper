import re
import time
from urllib.parse import urlsplit, urlunsplit

from bs4 import BeautifulSoup
import requests

from sources import REQUEST_HEADERS

BASE_URL = "https://jobs.dou.ua/vacancies/"


def parse_jobs(soup):
    jobs = []
    for card in soup.select("li.l-vacancy"):
        link = card.select_one("a.vt")
        if not link:
            continue
        match = re.search(r"/vacancies/(\d+)/", link.get("href", ""))
        if not match:
            continue
        company = card.select_one("a.company")
        location = card.select_one(".cities")
        description = card.select_one(".sh-info")
        salary = card.select_one(".salary")
        location_text = location.get_text(" ", strip=True) if location else None
        title = link.get_text(" ", strip=True)
        format_text = f"{location_text or ''} {title}".casefold()
        remote = True if re.search(r"віддалено|удаленно|\bremote\b", format_text) else None
        parts = urlsplit(link["href"])
        jobs.append({
            "id": match[1], "source": "dou", "title": title,
            "company": company.get_text(" ", strip=True).replace("\xa0", " ").strip() if company else None,
            "description": description.get_text(" ", strip=True) if description else None,
            "url": urlunsplit((parts.scheme, parts.netloc, parts.path, "", "")),
            "location": location_text,
            "salary": salary.get_text(" ", strip=True) if salary else None,
            "remote": remote, "experience_years": None, "english_level": None,
            "details": [location_text] if location_text else [],
        })
    return jobs


def scrape_jobs(keyword, max_pages=3):
    jobs = {}
    with requests.Session() as session:
        session.headers.update(REQUEST_HEADERS)
        response = session.get(BASE_URL, params={"search": keyword}, timeout=(10, 20))
        response.raise_for_status()
        soup = BeautifulSoup(response.content.decode("utf-8"), "html.parser")
        cards = soup.select("li.l-vacancy")
        for job in parse_jobs(soup):
            jobs[job["id"]] = job
        token = re.search(r'window.CSRF_TOKEN\s*=\s*"([^"]+)"', str(soup))
        count = len(cards)
        has_more = soup.select_one(".more-btn a") is not None
        for _ in range(1, max_pages):
            if not has_more or not token:
                break
            time.sleep(0.5)
            response = session.post(
                BASE_URL + "xhr-load/", params={"search": keyword},
                data={"csrfmiddlewaretoken": token[1], "count": count},
                headers={"Referer": response.url}, timeout=(10, 20),
            )
            response.raise_for_status()
            payload = response.json()
            if payload.get("error"):
                raise ValueError("DOU could not load the next page")
            page_soup = BeautifulSoup(payload.get("html", ""), "html.parser")
            page_jobs = parse_jobs(page_soup)
            if not page_jobs:
                break
            for job in page_jobs:
                jobs[job["id"]] = job
            count += payload.get("num", len(page_jobs))
            has_more = not payload.get("last", True)
    return list(jobs.values())
