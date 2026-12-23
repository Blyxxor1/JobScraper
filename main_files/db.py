from psycopg.rows import dict_row

from database.connection import get_connection
from sources import SOURCES

JOB_FIELDS = (
    "id", "title", "company", "description", "url", "english_level",
    "location", "salary", "experience_years", "remote", "details",
)
ENGLISH_LEVELS = ("A1", "A2", "B1", "B2", "C1", "C2")
SEARCH_MODES = {"title": "Назва посади", "full_text": "Назва й опис"}


def check_schema():
    with get_connection() as conn:
        columns = conn.execute("""
            SELECT column_name FROM information_schema.columns
            WHERE table_schema = 'public' AND table_name = 'jobs'
        """).fetchall()
    if not {"source", "updated_at"}.issubset({row[0] for row in columns}):
        raise RuntimeError(
            "Виконай database/schema.sql у базі djinni_jobs як postgres, "
            "потім запусти бота ще раз."
        )


def save_jobs_to_db(jobs):
    rows = []
    for job in jobs:
        job_id = str(job.get("id") or "").strip()
        if not job_id or not job.get("title"):
            continue
        source = job.get("source", "djinni")
        if source not in SOURCES:
            raise ValueError("Невідоме джерело вакансії")
        rows.append({
            **dict.fromkeys(JOB_FIELDS),
            **job,
            "id": job_id,
            "source": source,
        })
    if not rows:
        return 0
    with get_connection() as conn:
        with conn.cursor() as cursor:
            cursor.executemany("""
                INSERT INTO public.jobs (
                    id, source, title, company, description, url, english_level,
                    location, salary, experience_years, remote, details
                ) VALUES (
                    %(id)s, %(source)s, %(title)s, %(company)s, %(description)s,
                    %(url)s, %(english_level)s, %(location)s, %(salary)s,
                    %(experience_years)s, %(remote)s, %(details)s
                )
                ON CONFLICT (source, id) DO UPDATE SET
                    title = EXCLUDED.title,
                    company = EXCLUDED.company,
                    description = EXCLUDED.description,
                    url = EXCLUDED.url,
                    english_level = EXCLUDED.english_level,
                    location = EXCLUDED.location,
                    salary = EXCLUDED.salary,
                    experience_years = EXCLUDED.experience_years,
                    remote = EXCLUDED.remote,
                    details = EXCLUDED.details,
                    updated_at = CURRENT_TIMESTAMP
            """, rows)
    return len(rows)


def _pattern(text):
    # User input is a literal substring, including % and _.
    return "%" + text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


def search_jobs(
    keyword, company=None, max_experience=None, remote_only=None,
    english_level=None, salary=None, *, source=None, limit=5, offset=0,
    as_dict=False, search_mode="title", exclude_titles=None,
):
    if search_mode not in SEARCH_MODES:
        raise ValueError("Невідомий режим пошуку")
    if exclude_titles is None:
        exclude_titles = []
    if isinstance(exclude_titles, str) or len(exclude_titles) > 10:
        raise ValueError("Передай список до 10 виключень")
    if any(not isinstance(term, str) or not term.strip() or len(term) > 100 for term in exclude_titles):
        raise ValueError("Виключення мають бути непорожніми рядками до 100 символів")
    if source is not None and source not in SOURCES:
        raise ValueError("Невідоме джерело")
    if max_experience is not None and (
        isinstance(max_experience, bool) or not isinstance(max_experience, int)
        or max_experience < 0
    ):
        raise ValueError("Досвід має бути невід'ємним цілим числом")
    if remote_only is not None and not isinstance(remote_only, bool):
        raise ValueError("Формат роботи має бути True, False або None")
    if english_level is not None:
        english_level = english_level.strip().upper()
        if english_level not in ENGLISH_LEVELS:
            raise ValueError("Невідомий рівень англійської")
    if not 1 <= limit <= 201 or offset < 0:
        raise ValueError("Неправильні параметри сторінки")

    columns = "id, title, company, url, experience_years, remote, salary, english_level"
    if as_dict:
        columns += ", source, location, updated_at"
    conditions = [
        "title ILIKE %s",
        "id NOT LIKE 'test-%%'",
        "source = ANY(%s)",
    ]
    pattern = _pattern(keyword.strip())
    params = [pattern, list(SOURCES)]
    if search_mode == "full_text":
        conditions[0] = "(title ILIKE %s OR description ILIKE %s)"
        params.insert(1, pattern)
    for term in exclude_titles:
        conditions.append("COALESCE(title, '') NOT ILIKE %s")
        params.append(_pattern(term.strip()))
    for value, condition in (
        (company, "company ILIKE %s"),
        (max_experience, "experience_years <= %s"),
        (remote_only, "remote = %s"),
        (english_level, "english_level = %s"),
        (salary, "salary = %s"),
        (source, "source = %s"),
    ):
        if value is not None:
            conditions.append(condition)
            params.append(_pattern(value.strip()) if condition.startswith("company ") else value)
    query = (
        f"SELECT {columns} FROM public.jobs WHERE "
        + " AND ".join(conditions)
        + " ORDER BY CASE WHEN title ILIKE %s THEN 0 ELSE 1 END, updated_at DESC, source, id LIMIT %s OFFSET %s"
    )
    params.extend([pattern, limit, offset])
    with get_connection() as conn:
        with conn.cursor(row_factory=dict_row if as_dict else None) as cursor:
            cursor.execute(query, params)
            return cursor.fetchall()
