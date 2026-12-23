import time

from bs4 import BeautifulSoup
import requests

API_URL = "https://api.rabota.ua/vacancy/search"
PAGE_SIZE = 20


def parse_job(item):
    salary_from, salary_to = item.get("salaryFrom"), item.get("salaryTo")
    salary = None
    if salary_from and salary_to:
        salary = f"{salary_from}–{salary_to} грн"
    elif item.get("salary"):
        salary = f"{item['salary']} грн"
    elif salary_from:
        salary = f"Від {salary_from} грн"
    elif salary_to:
        salary = f"До {salary_to} грн"
    description = BeautifulSoup(item.get("shortDescription") or "", "html.parser").get_text(" ", strip=True)
    badges = [badge.get("name", "") for badge in item.get("badges", [])]
    remote = True if any(
        marker in badge.casefold() for badge in badges
        for marker in ("віддален", "удален", "remote")
    ) else None
    return {
        "id": str(item["id"]), "source": "robota", "title": item["name"],
        "company": item.get("companyName"), "description": description,
        "url": f"https://robota.ua/company{item['notebookId']}/vacancy{item['id']}",
        "salary": salary, "location": item.get("cityName"), "remote": remote,
        "experience_years": None, "english_level": None, "details": badges,
    }


def scrape_jobs(keyword, max_pages=3):
    jobs = {}
    with requests.Session() as session:
        for page in range(max_pages):
            response = session.get(
                API_URL, params={"keyWords": keyword, "count": PAGE_SIZE, "page": page},
                timeout=(10, 20),
            )
            response.raise_for_status()
            payload = response.json()
            if payload.get("errorMessage"):
                raise ValueError("robota.ua could not complete the search")
            items = payload["documents"]
            for item in items:
                if item.get("id") and item.get("name"):
                    job = parse_job(item)
                    jobs[job["id"]] = job
            if not items or (page + 1) * PAGE_SIZE >= payload.get("total", 0):
                break
            if page + 1 < max_pages:
                time.sleep(0.5)
    return list(jobs.values())
