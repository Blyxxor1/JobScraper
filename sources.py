"""Shared source names and public search links."""
from urllib.parse import urlencode

SOURCES = {
    "djinni": "Djinni",
    "dou": "DOU",
    "robota": "robota.ua",
    "linkedin": "LinkedIn · Україна",
}
REQUEST_HEADERS = {"User-Agent": "JobSearchBot/1.0 (+local personal project)"}


def search_url(source, keyword):
    endpoints = {
        "djinni": ("https://djinni.co/jobs/", {"all_keywords": keyword, "search_type": "full-text"}),
        "dou": ("https://jobs.dou.ua/vacancies/", {"search": keyword}),
        "robota": ("https://robota.ua/zapros", {"keywords": keyword}),
        "linkedin": ("https://www.linkedin.com/jobs/search/", {"keywords": keyword, "location": "Ukraine"}),
    }
    endpoint, params = endpoints[source]
    return endpoint + "?" + urlencode(params)
