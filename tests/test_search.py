import asyncio
from contextlib import contextmanager
from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

import bot
import db
from database.connection import get_connection


@pytest.fixture
def transaction(monkeypatch):
    connection = get_connection()

    @contextmanager
    def borrow_connection():
        yield connection

    monkeypatch.setattr(db, "get_connection", borrow_connection)
    try:
        yield connection
    finally:
        connection.rollback()
        connection.close()


def test_upsert_sources_and_optional_filters(transaction):
    unique_id = "regression-verification-2026"
    jobs = [
        {"id": unique_id, "source": "djinni", "title": "Verification %_ Python", "company": "MixedCase", "remote": False, "experience_years": 0, "english_level": "B2"},
        {"id": unique_id, "source": "robota", "title": "Verification %_ Python", "remote": True},
    ]
    assert db.save_jobs_to_db(jobs) == 2
    assert db.save_jobs_to_db([{**jobs[0], "salary": "$$$"}]) == 1
    rows = db.search_jobs("Verification %_", source="djinni", company="mixed", max_experience=0, remote_only=False, english_level="b2", salary="$$$", as_dict=True)
    assert len(rows) == 1
    assert rows[0]["id"] == unique_id
    assert rows[0]["remote"] is False
    assert db.search_jobs("Verification %_", source="djinni", remote_only=True) == []
    assert db.search_jobs("Verification %_", source="robota", max_experience=0) == []
    assert len(db.search_jobs("Verification %_", source="robota")) == 1
    assert db.save_jobs_to_db([{"id": "", "title": "Skipped"}]) == 0


def test_pagination_and_literal_parameters(transaction):
    jobs = [{"id": f"verification-page-{i:02}", "title": "Pagination verification"} for i in range(12)]
    db.save_jobs_to_db(jobs)
    first = db.search_jobs("Pagination verification", limit=5)
    second = db.search_jobs("Pagination verification", limit=5, offset=5)
    assert len(first) == len(second) == 5
    assert not {row[0] for row in first} & {row[0] for row in second}
    assert db.search_jobs("' OR 1=1 --") == []


def test_bot_text_input_filters_and_cancel(monkeypatch):
    message = SimpleNamespace(text="0", reply_text=AsyncMock())
    update = SimpleNamespace(effective_message=message)
    context = SimpleNamespace(user_data={"state": "experience"})
    asyncio.run(bot.handle_search_text(update, context))
    assert context.user_data["filters"]["max_experience"] == 0
    message.text = "-1"
    context.user_data["state"] = "experience"
    asyncio.run(bot.handle_search_text(update, context))
    assert context.user_data["state"] == "experience"
    message.text = "Скасувати"
    asyncio.run(bot.handle_search_text(update, context))
    assert "state" not in context.user_data
    assert context.user_data["filters"]["max_experience"] == 0


def test_result_pages_and_escaping():
    row = dict(id="1", title="<script> & Python", company="A&B", url="https://example.com/job", experience_years=0, remote=False, salary=None, english_level=None, source="djinni", location=None)
    snapshot = dict(id="snapshot", rows=[deepcopy(row) for _ in range(12)], keyword="Python", filters=bot.DEFAULT_FILTERS.copy(), truncated=False)
    text, markup = bot.page_content(snapshot, 0)
    assert "&lt;script&gt;" in text
    assert len(text) < 4096
    assert any(button.callback_data == "jobs:page:snapshot:1" for line in markup.inline_keyboard for button in line)
    last, last_markup = bot.page_content(snapshot, 2)
    assert "3/3" in last
    assert sum(button.url is not None for line in last_markup.inline_keyboard for button in line) == 2


def test_search_failure_releases_busy_flag(monkeypatch):
    def fail(*args, **kwargs):
        raise RuntimeError("failure")

    monkeypatch.setattr(bot.service, "refresh", fail)
    context = SimpleNamespace(user_data={})
    message = SimpleNamespace(reply_text=AsyncMock())
    with pytest.raises(RuntimeError):
        asyncio.run(bot.run_search(message, context, "Python"))
    assert context.user_data["busy"] is False


def test_stale_pagination_is_rejected():
    query = SimpleNamespace(data="jobs:page:old:1", answer=AsyncMock())
    update = SimpleNamespace(callback_query=query)
    context = SimpleNamespace(user_data={})
    asyncio.run(bot.handle_callback(update, context))
    assert query.answer.call_args.kwargs["show_alert"] is True


def test_service_cache_and_source_failure(monkeypatch):
    import requests
    import job_service

    calls = []

    def scrape(keyword, max_pages, **kwargs):
        calls.append((keyword, max_pages))
        return [{"id": "123", "title": "Example"}]

    monkeypatch.setitem(job_service.SCRAPERS, "djinni", scrape)
    monkeypatch.setattr(job_service, "save_jobs_to_db", lambda rows: len(rows))
    instance = job_service.JobService()
    assert instance.refresh("Python", "djinni", 1).saved == 1
    assert instance.refresh("Python", "djinni", 1).saved == 0
    assert len(calls) == 1
    assert instance.refresh("Python", "djinni", 3).saved == 1

    def fail(*args, **kwargs):
        raise requests.Timeout()

    monkeypatch.setitem(job_service.SCRAPERS, "robota", fail)
    assert instance.refresh("Python", "robota").warnings


def test_startup_registers_commands_without_network(monkeypatch):
    import main
    from telegram.ext import Application, CallbackQueryHandler, CommandHandler

    applications = []
    monkeypatch.setattr(Application, "run_polling", lambda app, **kwargs: applications.append(app))
    main.main()
    handlers = applications[0].handlers[0]
    commands = set().union(*(h.commands for h in handlers if isinstance(h, CommandHandler)))
    assert commands == {"start", "search", "filters", "cancel"}
    assert any(isinstance(h, CallbackQueryHandler) for h in handlers)


def test_search_results_are_reachable_from_button(monkeypatch):
    import job_service

    row = dict(id="1", title="Python", company="Company", url="https://example.com/job", experience_years=0, remote=True, salary=None, english_level="B2", source="djinni", location=None)
    monkeypatch.setattr(bot.service, "refresh", lambda *args, **kwargs: job_service.RefreshResult(1, []))
    monkeypatch.setattr(bot, "search_jobs", lambda *args, **kwargs: [row])
    context = SimpleNamespace(user_data={"state": "keyword"})
    message = SimpleNamespace(text="Python", reply_text=AsyncMock())
    update = SimpleNamespace(effective_message=message)
    asyncio.run(bot.handle_search_text(update, context))
    assert context.user_data["snapshot"]["rows"] == [row]
    assert context.user_data["busy"] is False
    assert "state" not in context.user_data
    assert message.reply_text.call_args.kwargs["reply_markup"].inline_keyboard


@pytest.mark.parametrize("field,value,key,expected", [
    ("source", "robota", "source", "robota"),
    ("source", "all", "source", None),
    ("remote", "false", "remote_only", False),
    ("remote", "all", "remote_only", None),
    ("english", "B2", "english_level", "B2"),
    ("pages", "5", "pages", 5),
])
def test_filter_buttons(field, value, key, expected):
    message = SimpleNamespace(reply_text=AsyncMock())
    query = SimpleNamespace(data=f"jobs:set:{field}:{value}", answer=AsyncMock(), message=message)
    update = SimpleNamespace(callback_query=query, effective_message=message)
    context = SimpleNamespace(user_data={})
    asyncio.run(bot.handle_callback(update, context))
    assert context.user_data["filters"][key] == expected


def test_djinni_normalizes_utf8_card():
    from bs4 import BeautifulSoup
    from scraper import parse_jobs

    html = """<div class="job-item" id="job-item-123">
    <header><h2 class="job-item__position">Python</h2><span class="font-weight-500">Company</span></header>
    <a href="/jobs/123-python/">Python</a>
    <div class="fw-medium d-flex flex-wrap align-items-center column-gap-1">
    <span>Тільки віддалено</span><span>Без досвіду</span><span>Англійська - B2</span></div>
    <span class="location-text">Україна</span>
    </div>"""
    row = parse_jobs(BeautifulSoup(html, "html.parser"))[0]
    assert row["remote"] is True
    assert row["experience_years"] == 0
    assert row["english_level"] == "B2"
    assert row["location"] == "Україна"
    assert row["source"] == "djinni"


def test_title_search_excludes_mentions_in_descriptions(transaction):
    prefix = "relevance-verification-"
    jobs = [
        {"id": prefix + "1", "title": "Python Developer", "description": "Build APIs"},
        {"id": prefix + "2", "title": "Product Analyst", "description": "Python Developer for analytics"},
        {"id": prefix + "3", "title": "Data Scientist", "description": "Python Developer skills required"},
        {"id": prefix + "4", "title": "Python Developer Odoo", "description": "ERP"},
    ]
    db.save_jobs_to_db(jobs)
    strict = db.search_jobs("Python Developer", limit=201, as_dict=True)
    strict_ids = {row["id"] for row in strict if row["id"].startswith(prefix)}
    assert strict_ids == {prefix + "1", prefix + "4"}
    excluded = db.search_jobs("Python Developer", exclude_titles=["ODOO"], limit=201, as_dict=True)
    excluded_ids = {row["id"] for row in excluded if row["id"].startswith(prefix)}
    assert excluded_ids == {prefix + "1"}
    broad = db.search_jobs("Python Developer", search_mode="full_text", limit=201, as_dict=True)
    relevant = [row for row in broad if row["id"].startswith(prefix)]
    assert len(relevant) == 4
    assert all("Python Developer" in row["title"] for row in relevant[:2])


def test_exclusions_are_literal_and_validated(transaction):
    db.save_jobs_to_db([
        {"id": "exclude-verification-1", "title": "ExcludeVerify 100% Python"},
        {"id": "exclude-verification-2", "title": "ExcludeVerify Regular Python"},
    ])
    rows = db.search_jobs("ExcludeVerify", exclude_titles=["100%"], as_dict=True)
    assert [row["id"] for row in rows] == ["exclude-verification-2"]
    with pytest.raises(ValueError):
        db.search_jobs("Python", exclude_titles="odoo")
    with pytest.raises(ValueError):
        db.search_jobs("Python", search_mode="invalid")


def test_exclusion_input_and_reset():
    message = SimpleNamespace(text="Odoo, Data Scientist, odoo", reply_text=AsyncMock())
    context = SimpleNamespace(user_data={"state": "exclude_titles"})
    update = SimpleNamespace(effective_message=message)
    asyncio.run(bot.handle_search_text(update, context))
    assert context.user_data["filters"]["exclude_titles"] == ("odoo", "data scientist")
    message.text = "-"
    context.user_data["state"] = "exclude_titles"
    asyncio.run(bot.handle_search_text(update, context))
    assert context.user_data["filters"]["exclude_titles"] == ()


def test_search_mode_button_and_legacy_filter_state():
    message = SimpleNamespace(reply_text=AsyncMock())
    query = SimpleNamespace(data="jobs:set:search_mode:full_text", answer=AsyncMock(), message=message)
    context = SimpleNamespace(user_data={"filters": {"source": "workua"}})
    update = SimpleNamespace(callback_query=query, effective_message=message)
    asyncio.run(bot.handle_callback(update, context))
    assert context.user_data["filters"]["source"] is None
    assert context.user_data["filters"]["search_mode"] == "full_text"


def test_djinni_source_uses_selected_search_mode():
    from urllib.parse import parse_qs, urlsplit
    from scraper import build_search_url

    title = parse_qs(urlsplit(build_search_url("Python", search_mode="title")).query)
    broad = parse_qs(urlsplit(build_search_url("Python", search_mode="full_text")).query)
    assert title["search_type"] == ["title-only"]
    assert broad["search_type"] == ["full-text"]
