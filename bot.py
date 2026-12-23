import asyncio
from html import escape
import logging
from math import ceil
from uuid import uuid4

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, ReplyKeyboardMarkup
from telegram.error import BadRequest

from db import ENGLISH_LEVELS, SEARCH_MODES, SOURCES, search_jobs
from job_service import service

logger = logging.getLogger(__name__)
PAGE_SIZE = 5
MAX_RESULTS = 200
DEFAULT_FILTERS = {
    "company": None, "max_experience": None, "remote_only": None,
    "english_level": None, "source": None, "pages": 3,
    "search_mode": "title", "exclude_titles": (),
}
keyboard = ReplyKeyboardMarkup(
    [["Пошук вакансій", "Фільтри"], ["Головне меню"]],
    resize_keyboard=True, is_persistent=True,
)
cancel_keyboard = ReplyKeyboardMarkup([["Скасувати"]], resize_keyboard=True)


def user_filters(context):
    values = context.user_data.setdefault("filters", DEFAULT_FILTERS.copy())
    for key, value in DEFAULT_FILTERS.items():
        values.setdefault(key, value)
    if values["source"] is not None and values["source"] not in SOURCES:
        values["source"] = None
    return values


def filters_text(values):
    remote = {None: "Усі", True: "Віддалено", False: "Офіс"}
    experience = values["max_experience"]
    return (
        f"Джерело: {SOURCES.get(values['source'], 'Усі джерела')}\n"
        f"Шукати в: {SEARCH_MODES[values.get('search_mode', 'title')]}\n"
        f"Виключити з назв: {', '.join(values.get('exclude_titles', ())) or 'Немає'}\n"
        f"Компанія: {values['company'] or 'Будь-яка'}\n"
        f"Максимальний досвід: {str(experience) + ' р.' if experience is not None else 'Без обмеження'}\n"
        f"Формат: {remote[values['remote_only']]}\n"
        f"Англійська: {values['english_level'] or 'Будь-яка'}\n"
        f"Сторінок джерела: {values['pages']}"
    )


def filters_markup():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("Джерело", callback_data="jobs:source"),
         InlineKeyboardButton("Компанія", callback_data="jobs:company")],
        [InlineKeyboardButton("Де шукати", callback_data="jobs:search_mode"),
         InlineKeyboardButton("Виключити з назв", callback_data="jobs:exclude_titles")],
        [InlineKeyboardButton("Досвід", callback_data="jobs:experience"),
         InlineKeyboardButton("Формат роботи", callback_data="jobs:remote")],
        [InlineKeyboardButton("Англійська", callback_data="jobs:english"),
         InlineKeyboardButton("Сторінки джерела", callback_data="jobs:pages")],
        [InlineKeyboardButton("Знайти", callback_data="jobs:run"),
         InlineKeyboardButton("Скинути", callback_data="jobs:reset")],
        [InlineKeyboardButton("Головне меню", callback_data="jobs:home")],
    ])


async def start(update, context):
    context.user_data.pop("state", None)
    context.user_data.pop("snapshot", None)
    context.user_data["request_id"] = uuid4().hex
    name = escape(update.effective_user.first_name)
    await update.effective_message.reply_text(
        f"Привіт, {name}! 👋\n\n"
        "Шукай вакансії з Djinni, DOU, robota.ua та LinkedIn по Україні. "
        "За замовчуванням слово шукається в назві посади. "
        "Налаштуй фільтри або натисни «Пошук вакансій».\n\n"
        "/search python — швидкий пошук\n"
        "/filters — налаштування\n"
        "/cancel — скасувати введення\n\n"
        "Якщо сайт обмежує автоматичний доступ, бот покаже попередження та посилання на пошук.",
        parse_mode="HTML", reply_markup=keyboard,
    )


async def cancel_search(update, context):
    context.user_data.pop("state", None)
    context.user_data["request_id"] = uuid4().hex
    await update.effective_message.reply_text(
        "Пошук скасовано. Фільтри збережено.", reply_markup=keyboard,
    )


async def ask_search(update, context):
    context.user_data["state"] = "keyword"
    await update.effective_message.reply_text(
        "Введи слово або фразу для пошуку, наприклад Python чи Frontend.\n\n"
        + filters_text(user_filters(context)),
        reply_markup=cancel_keyboard,
    )


async def show_filters(update, context):
    context.user_data.pop("state", None)
    await update.effective_message.reply_text(
        "Налаштування пошуку\n\n" + filters_text(user_filters(context))
        + "\n\nАнглійська — точний рівень вимоги. "
        "Увімкнені фільтри досвіду й англійської виключають вакансії без цих даних.",
        reply_markup=filters_markup(),
    )


def page_content(snapshot, page):
    rows = snapshot["rows"]
    total_pages = max(1, ceil(len(rows) / PAGE_SIZE))
    start_index = page * PAGE_SIZE
    parts = [
        f"<b>Пошук: {escape(snapshot['keyword'])}</b>",
        escape(filters_text(snapshot["filters"])),
        f"Сторінка {page + 1}/{total_pages} · знайдено {len(rows)}"
        + ("+ (показано перші 200)" if snapshot["truncated"] else ""),
    ]
    buttons = []
    for number, row in enumerate(rows[start_index:start_index + PAGE_SIZE], start_index + 1):
        experience = row["experience_years"]
        remote = {True: "Віддалено", False: "Офіс", None: "Не вказано"}[row["remote"]]
        parts.append(
            f"<b>{number}. {escape((row['title'] or 'Без назви')[:150])}</b>\n"
            f"{escape((row['company'] or 'Компанію не вказано')[:90])}\n"
            f"Зарплата: {escape((row['salary'] or 'Не вказано')[:70])}\n"
            f"Досвід: {str(experience) + ' р.' if experience is not None else 'Не вказано'}"
            f" · {remote} · Англійська: {escape(row['english_level'] or 'Не вказано')}\n"
            f"{escape((row['location'] or 'Локацію не вказано')[:90])}"
            f" · {SOURCES[row['source']]}"
        )
        if row["url"] and row["url"].startswith("https://"):
            buttons.append([InlineKeyboardButton(
                f"{number}. Відкрити вакансію", url=row["url"],
            )])
    navigation = []
    if page > 0:
        navigation.append(InlineKeyboardButton(
            "← Назад", callback_data=f"jobs:page:{snapshot['id']}:{page - 1}",
        ))
    if page + 1 < total_pages:
        navigation.append(InlineKeyboardButton(
            "Далі →", callback_data=f"jobs:page:{snapshot['id']}:{page + 1}",
        ))
    if navigation:
        buttons.append(navigation)
    buttons.append([
        InlineKeyboardButton("Новий пошук", callback_data="jobs:new"),
        InlineKeyboardButton("Фільтри", callback_data="jobs:filters"),
    ])
    return "\n\n".join(parts), InlineKeyboardMarkup(buttons)


async def run_search(message, context, keyword):
    if context.user_data.get("busy"):
        await message.reply_text("Попередній пошук ще виконується. Зачекай або натисни «Скасувати».")
        return
    request_id = uuid4().hex
    context.user_data["request_id"] = request_id
    context.user_data["busy"] = True
    context.user_data.pop("state", None)
    context.user_data.pop("snapshot", None)
    context.user_data["keyword"] = keyword
    values = user_filters(context).copy()
    try:
        await message.reply_text(
            f"Шукаю «{keyword}». Перевіряю до {values['pages']} сторінок на джерело. "
            "Це може зайняти до кількох хвилин.",
            reply_markup=keyboard,
        )
        refreshed = await asyncio.to_thread(
            service.refresh, keyword, values["source"], values["pages"],
            search_mode=values["search_mode"],
        )
        rows = await asyncio.to_thread(
            search_jobs, keyword, company=values["company"],
            max_experience=values["max_experience"],
            remote_only=values["remote_only"], english_level=values["english_level"],
            source=values["source"], limit=MAX_RESULTS + 1, as_dict=True,
            search_mode=values["search_mode"], exclude_titles=values["exclude_titles"],
        )
        if context.user_data.get("request_id") != request_id:
            return
        for warning in refreshed.warnings:
            await message.reply_text(warning)
        if refreshed.links:
            await message.reply_text(
                "Відкрити пошук на сайті:",
                reply_markup=InlineKeyboardMarkup([
                    [InlineKeyboardButton(name, url=url)]
                    for name, url in refreshed.links.items()
                ]),
            )
        if not rows:
            await message.reply_text(
                ("Серед доступних збережених вакансій збігів немає. "
                 if refreshed.warnings else "Вакансій за цими умовами не знайдено. ")
                + "Спробуй інше слово, "
                "послаб фільтри, збільш кількість сторінок джерела "
                "або вибери «Де шукати → Назва й опис».",
                reply_markup=filters_markup(),
            )
            return
        snapshot = {
            "id": uuid4().hex[:10], "keyword": keyword, "filters": values,
            "rows": rows[:MAX_RESULTS], "truncated": len(rows) > MAX_RESULTS,
        }
        context.user_data["snapshot"] = snapshot
        text, markup = page_content(snapshot, 0)
        await message.reply_text(
            text, parse_mode="HTML", reply_markup=markup, disable_web_page_preview=True,
        )
    finally:
        context.user_data["busy"] = False


async def search(update, context):
    keyword = " ".join(context.args).strip()
    if not keyword:
        await ask_search(update, context)
        return
    if len(keyword) > 100:
        await update.effective_message.reply_text("Введи до 100 символів.")
        return
    await run_search(update.effective_message, context, keyword)


async def handle_search_text(update, context):
    message = update.effective_message
    text = message.text.strip()
    if text == "Скасувати":
        await cancel_search(update, context)
        return
    if text == "Головне меню":
        await start(update, context)
        return
    if context.user_data.get("busy"):
        await message.reply_text("Пошук ще виконується. Зачекай або надішли /cancel.")
        return
    if text == "Пошук вакансій":
        await ask_search(update, context)
        return
    if text == "Фільтри":
        await show_filters(update, context)
        return
    state = context.user_data.get("state")
    if not text or len(text) > 100:
        await message.reply_text("Введи від 1 до 100 символів.")
        return
    if state == "keyword":
        await run_search(message, context, text)
        return
    values = user_filters(context)
    if state == "experience":
        if text == "-":
            values["max_experience"] = None
        elif text.isascii() and text.isdecimal() and 0 <= int(text) <= 80:
            values["max_experience"] = int(text)
        else:
            await message.reply_text("Введи ціле число від 0 до 80 або - для скидання.")
            return
    elif state == "company":
        values["company"] = None if text == "-" else text
    elif state == "exclude_titles":
        terms = tuple(dict.fromkeys(term.strip().casefold() for term in text.split(",") if term.strip()))
        if text == "-":
            terms = ()
        if not terms and text != "-" or len(terms) > 10:
            await message.reply_text("Введи до 10 слів або фраз через кому. Для скидання введи -.")
            return
        values["exclude_titles"] = terms
    else:
        await message.reply_text(
            "Натисни «Пошук вакансій» або напиши /search python.", reply_markup=keyboard,
        )
        return
    await show_filters(update, context)


async def handle_callback(update, context):
    query = update.callback_query
    data = query.data.split(":")
    action = data[1]
    if action == "page":
        snapshot = context.user_data.get("snapshot")
        if not snapshot or len(data) != 4 or snapshot["id"] != data[2]:
            await query.answer("Цей пошук застарів. Почни новий.", show_alert=True)
            return
        page = int(data[3])
        if not 0 <= page < ceil(len(snapshot["rows"]) / PAGE_SIZE):
            await query.answer("Сторінка недоступна.")
            return
        await query.answer()
        text, markup = page_content(snapshot, page)
        try:
            await query.edit_message_text(
                text, parse_mode="HTML", reply_markup=markup, disable_web_page_preview=True,
            )
        except BadRequest as error:
            if "message is not modified" not in str(error).lower():
                raise
        return
    await query.answer()
    if action == "home":
        await start(update, context)
        return
    if context.user_data.get("busy"):
        await query.message.reply_text("Пошук ще виконується. Для скасування надішли /cancel.")
        return
    values = user_filters(context)
    if action == "new":
        await ask_search(update, context)
    elif action == "filters":
        await show_filters(update, context)
    elif action == "run":
        keyword = context.user_data.get("keyword")
        if keyword:
            await run_search(query.message, context, keyword)
        else:
            await ask_search(update, context)
    elif action == "reset":
        context.user_data["filters"] = DEFAULT_FILTERS.copy()
        await show_filters(update, context)
    elif action in {"company", "experience", "exclude_titles"}:
        context.user_data["state"] = action
        prompt = {
            "company": "Введи частину назви компанії або - для будь-якої.",
            "experience": "Введи максимальний досвід у роках: 0–80.\n0 — без досвіду, - — без обмеження.",
            "exclude_titles": "Які слова або фрази прибрати з назв вакансій?\n"
                "Наприклад: odoo, data scientist, analyst\n"
                "Введи до 10 виключень через кому або - для скидання.",
        }[action]
        await query.message.reply_text(prompt, reply_markup=cancel_keyboard)
    elif action in {"source", "remote", "english", "pages", "search_mode"}:
        choices = {
            "source": [("Усі джерела", "all")] + [(name, key) for key, name in SOURCES.items()],
            "remote": [("Усі формати", "all"), ("Віддалено", "true"), ("Офіс", "false")],
            "english": [("Будь-який", "all")] + [(level, level) for level in ENGLISH_LEVELS],
            "pages": [("1 сторінка", "1"), ("3 сторінки", "3"), ("5 сторінок", "5")],
            "search_mode": [(label, key) for key, label in SEARCH_MODES.items()],
        }
        markup = InlineKeyboardMarkup([
            [InlineKeyboardButton(label, callback_data=f"jobs:set:{action}:{value}")]
            for label, value in choices[action]
        ] + [[InlineKeyboardButton("Назад", callback_data="jobs:filters")]])
        await query.message.reply_text("Обери значення:", reply_markup=markup)
    elif action == "set" and len(data) == 4:
        field, value = data[2:]
        if field == "source" and value in {"all", *SOURCES}:
            values["source"] = None if value == "all" else value
        elif field == "remote" and value in {"all", "true", "false"}:
            values["remote_only"] = {"all": None, "true": True, "false": False}[value]
        elif field == "english" and value in {"all", *ENGLISH_LEVELS}:
            values["english_level"] = None if value == "all" else value
        elif field == "pages" and value in {"1", "3", "5"}:
            values["pages"] = int(value)
        elif field == "search_mode" and value in SEARCH_MODES:
            values["search_mode"] = value
        await show_filters(update, context)


async def handle_error(update, context):
    # Exception URLs may contain the bot token. Log only the exception class.
    logger.error("Bot operation failed: %s", type(context.error).__name__)
    if update and update.effective_message:
        await update.effective_message.reply_text(
            "Не вдалося завершити дію. Спробуй ще раз за хвилину. "
            "Якщо проблема повторюється, повідом власнику бота.",
            reply_markup=keyboard,
        )
