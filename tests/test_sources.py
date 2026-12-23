from bs4 import BeautifulSoup
import pytest
import requests

from dou import parse_jobs as parse_dou
from linkedin import parse_jobs as parse_linkedin
from robota import parse_job as parse_robota
from sources import SOURCES


def test_only_requested_sources_are_selectable():
    assert set(SOURCES) == {"djinni", "dou", "robota", "linkedin"}


def test_dou_public_card():
    html = '''<li class="l-vacancy"><a class="vt" href="https://jobs.dou.ua/companies/test/vacancies/123/?from=list">Python Developer</a><a class="company">Company</a><span class="cities">Київ, віддалено</span><span class="salary">$2000–3000</span><div class="sh-info">Python APIs</div></li>'''
    row = parse_dou(BeautifulSoup(html, "html.parser"))[0]
    assert row["id"] == "123"
    assert row["source"] == "dou"
    assert row["remote"] is True
    assert row["salary"] == "$2000–3000"
    assert row["url"].endswith("/123/")
    assert row["experience_years"] is None


def test_linkedin_public_card_unknown_format():
    html = '''<div class="base-card" data-entity-urn="urn:li:jobPosting:456"><a class="base-card__full-link" href="https://ua.linkedin.com/jobs/view/python-456?trackingId=x"></a><h3 class="base-search-card__title">Python</h3><h4 class="base-search-card__subtitle">Company</h4><span class="job-search-card__location">Kyiv, Ukraine</span></div>'''
    row = parse_linkedin(BeautifulSoup(html, "html.parser"))[0]
    assert row["source"] == "linkedin"
    assert row["id"] == "456"
    assert row["remote"] is None
    assert "trackingId" not in row["url"]


def test_robota_salary_and_unknown_fields():
    row = parse_robota(dict(id=123, notebookId=4, name="Python", companyName="Company", salaryFrom=20000, salaryTo=30000, shortDescription="<p>Python APIs</p>"))
    assert row["salary"] == "20000–30000 грн"
    assert row["description"] == "Python APIs"
    assert row["url"] == "https://robota.ua/company4/vacancy123"
    assert row["experience_years"] is None
    assert row["remote"] is None


def test_blocked_source_exposes_browser_search(monkeypatch):
    import job_service

    def blocked(*args, **kwargs):
        raise requests.HTTPError()

    monkeypatch.setitem(job_service.SCRAPERS, "robota", blocked)
    result = job_service.JobService().refresh("Python developer", "robota", pages=1)
    assert result.saved == 0
    assert result.warnings
    assert result.links["robota.ua"].endswith("keywords=Python+developer")


def test_dou_load_more_uses_visible_count(monkeypatch):
    import dou
    from unittest.mock import MagicMock

    initial = '''<script>window.CSRF_TOKEN = "public-csrf";</script><li class="l-vacancy"><a class="vt" href="https://jobs.dou.ua/companies/a/vacancies/1/">Python 1</a></li><div class="more-btn"><a>More</a></div>'''
    more = '''<li class="l-vacancy"><a class="vt" href="https://jobs.dou.ua/companies/a/vacancies/2/">Python 2</a></li>'''
    session = MagicMock()
    session.__enter__.return_value = session
    session.get.return_value.content = initial.encode()
    session.get.return_value.url = "https://jobs.dou.ua/vacancies/?search=Python"
    session.post.return_value.json.return_value = {"html": more, "num": 1, "last": True}
    monkeypatch.setattr(dou.requests, "Session", lambda: session)
    monkeypatch.setattr(dou.time, "sleep", lambda _: None)
    rows = dou.scrape_jobs("Python", 3)
    assert [row["id"] for row in rows] == ["1", "2"]
    assert session.post.call_args.kwargs["data"]["count"] == 1
    assert session.post.call_count == 1
