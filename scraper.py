import requests
import json
import re
import logging
import time
from bs4 import BeautifulSoup
from urllib.parse import urljoin, urlencode

base_url = "https://djinni.co"
logger = logging.getLogger(__name__)

def build_search_url(keyword="Python", page=1, search_mode="full_text"):
    params = {
        "all_keywords": keyword,
        "search_type": "title-only" if search_mode == "title" else "full-text",
        "page": page
    }

    return f"https://djinni.co/jobs/?{urlencode(params)}"

def fetch_page(url):
    r = requests.get(url, timeout=(10, 20))
    r.raise_for_status()
    return BeautifulSoup(r.content.decode("utf-8"), "html.parser")

def parse_jobs(soup):
    jobs = []

    for card in soup.select(".job-item"):
        title = card.select_one(".job-item__position")
        company = card.select_one("header .font-weight-500")
        link = card.select_one('a[href^="/jobs/"]')
        description = card.select_one(".js-original-text")
        if not description:
            description = card.select_one(".js-truncated-text")
        salary = card.select_one("header .text-success.text-nowrap")
        if salary is None:
            salary = card.select_one("header .text-body-tertiary.fw-medium")
        job_url = (
            urljoin(base_url, link.get("href"))
            if link else None
        )

        job_id = card.get("id", "").removeprefix("job-item-")
        if not job_id or title is None:
            continue

        details = parse_job_details(card)
        normalized = normalize_details(details)

        job = ({
            "id": job_id,
            "source": "djinni",
            "title": title.get_text(strip=True) if title else None,
            "company": company.get_text(strip=True) if company else None,
            "salary": salary.get_text(strip=True) if salary else None,
            "description": (description.get_text(" ", strip=True) if description else None),
            "url": job_url,
            "details": details
        })

        job.update(normalized)
        location = card.select_one(".location-text")
        if location:
            job["location"] = location.get_text(" ", strip=True)
        jobs.append(job)
    return jobs

def parse_job_details(card):
    details = card.select_one(".fw-medium.d-flex.flex-wrap.align-items-center.column-gap-1")

    if not details:
        return []

    return [
        span.get_text(" ", strip=True)
        for span in details.select(":scope > span")
        if span.get_text(" ", strip=True) not in ("", "·")
    ]

def parse_experience(text):
    if text is None:
        return None

    text = text.strip().lower()

    if "без досвіду" in text:
        return 0

    if "досвід" not in text:
        return None
    
    match = re.search(r"\d+", text)

    return int(match.group()) if match else None 

def parse_english(text):
    if text is None:
        return None

    if "англійська" not in text.lower():
        return None

    match = re.search(
        r"\b(A1|A2|B1|B2|C1|C2)\b",
        text,
        re.IGNORECASE
    )

    return match.group().upper() if match else None

def normalize_details(details):
    result = {
        "experience_years": None,
        "english_level": None,
        "remote": None,
        "location": None
    }

    for text in details:
        text_lower = text.lower()

        experience = parse_experience(text)
        english = parse_english(text)

        if experience is not None:
            result["experience_years"] = experience

        if english is not None:
            result["english_level"] = english

        if "тільки віддалено" in text.lower():
            result["remote"] = True

        elif "тільки офіс" in text_lower:
            result["remote"] = False

        if text_lower == "весь світ":
            result["location"] = text

    return result

def get_next_page(soup, current_url):
    next_link = soup.select_one('a.page-link:has(use[href*="chevron-right"])')

    if not next_link:
        return None

    href = next_link.get("href")

    return urljoin(current_url, href) if href else None

def remove_duplicates(jobs):
    unique_jobs = []
    seen = set()

    for job in jobs:
        if job["id"] in seen:
            logger.debug("Duplicate job: %s", job['id'])
        else:
            seen.add(job["id"])
            unique_jobs.append(job)
    return unique_jobs

def save_to_json(jobs, filename=r"C:\Users\nazar\source\repos\djinni_scraper\jobs.json"):
    with open(filename, "w", encoding="utf-8") as f:
        json.dump(jobs, f, indent=4, ensure_ascii=False)

def filter_jobs(
    jobs,
    keyword=None,
    max_experience=None,
    remote_only=False
):
    filtered = []

    for job in jobs:
        if keyword:
            text = (
                (job.get("title") or "") + " " +
                (job.get("description") or "")
            ).lower()

            if keyword.lower() not in text:
                continue

        if max_experience is not None:
            experience = job.get("experience_years")

            if experience is None:
                continue

            if experience > max_experience:
                continue

        if remote_only and job.get("remote") is not True:
            continue

        filtered.append(job)

    return filtered

def scrape_jobs(keyword, max_pages=3, search_mode="full_text"):
    if not 1 <= max_pages <= 5:
        raise ValueError("Оберіть від 1 до 5 сторінок")
    url = build_search_url(keyword, search_mode=search_mode)
    jobs = []
    visited_urls = set()
    for page in range(max_pages):
        if url in visited_urls:
            print("Repeated page detected. Stopping.")
            break
    
        visited_urls.add(url)
    
        soup = fetch_page(url)
        page_jobs = parse_jobs(soup)
        if not page_jobs:
            if not soup.select_one(".job-item") and not soup.select_one("h1"):
                raise ValueError("Djinni returned an unexpected page")
            break
        jobs.extend(page_jobs)
    
        logger.info("Djinni page %s: %s jobs", page + 1, len(page_jobs))
    
        next_url = get_next_page(soup, url)
    
        if not next_url:
            print("Last page reached.")
            break
    
        if next_url in visited_urls:
            print("Pagination loop detected.")
            break
    
        url = next_url
        if page + 1 < max_pages:
            time.sleep(0.5)
    return remove_duplicates(jobs)

def main(): 
    try:   
        jobs = scrape_jobs("Python", max_pages=3)

        filtered_jobs = filter_jobs(
            jobs,
            keyword="FastAPI",
            max_experience=3,
            remote_only=True
        )
        save_to_json(jobs, r"C:\Users\nazar\source\repos\djinni_scraper\all_jobs.json")
        save_to_json(filtered_jobs, r"C:\Users\nazar\source\repos\djinni_scraper\filtered_jobs.json")

        print(f"Saved {len(jobs)} jobs")
    except requests.exceptions.RequestException as e:
        print(f"Scraping failed: {e}")
    
if __name__ == "__main__":
    main()
