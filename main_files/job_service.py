import logging
from collections import OrderedDict
import threading
import time
from dataclasses import dataclass, field

import requests

from dou import scrape_jobs as scrape_dou
from linkedin import scrape_jobs as scrape_linkedin
from robota import scrape_jobs as scrape_robota
from db import SEARCH_MODES, SOURCES, save_jobs_to_db
from scraper import scrape_jobs as scrape_djinni
from sources import search_url

logger = logging.getLogger(__name__)
SCRAPERS = {
    "djinni": scrape_djinni, "dou": scrape_dou, "robota": scrape_robota,
    "linkedin": scrape_linkedin,
}
REFRESH_SECONDS = 15 * 60


@dataclass
class RefreshResult:
    saved: int
    warnings: list[str]
    links: dict[str, str] = field(default_factory=dict)


class JobService:
    def __init__(self):
        self._lock = threading.Lock()
        self._refreshed = OrderedDict()

    def refresh(self, keyword, source=None, pages=3, force=False, search_mode="title"):
        if search_mode not in SEARCH_MODES:
            raise ValueError("Невідомий режим пошуку")
        if source is not None and source not in SCRAPERS:
            raise ValueError("Невідоме джерело")
        if not 1 <= pages <= 5:
            raise ValueError("Оберіть від 1 до 5 сторінок")
        saved = 0
        warnings = []
        links = {}
        with self._lock:
            selected_sources = [source] if source else list(SCRAPERS)
            for source_name in selected_sources:
                key = (keyword.casefold(), source_name, pages, search_mode)
                refreshed_at = self._refreshed.get(key)
                if not force and refreshed_at is not None and time.monotonic() - refreshed_at < REFRESH_SECONDS:
                    self._refreshed.move_to_end(key)
                    continue
                try:
                    options = {"max_pages": pages}
                    if source_name == "djinni":
                        options["search_mode"] = search_mode
                    jobs = SCRAPERS[source_name](keyword, **options)
                    saved += save_jobs_to_db(jobs)
                except (requests.RequestException, ValueError, KeyError, TypeError) as error:
                    logger.warning("Source %s failed: %s", source_name, type(error).__name__)
                    warnings.append(
                        f"{SOURCES[source_name]}: автоматично отримати вакансії зараз не вдалося. "
                        "Для цього джерела доступні лише раніше збережені записи. "
                        "Можна відкрити пошук на самому сайті."
                    )
                    links[SOURCES[source_name]] = search_url(source_name, keyword)
                    continue
                self._refreshed[key] = time.monotonic()
                self._refreshed.move_to_end(key)
                while len(self._refreshed) > 30:
                    self._refreshed.popitem(last=False)
        return RefreshResult(saved, warnings, links)

    def refresh_recent(self):
        with self._lock:
            searches = list(self._refreshed)
        for keyword, source, pages, search_mode in searches:
            self.refresh(keyword, source, pages, search_mode=search_mode)


service = JobService()
