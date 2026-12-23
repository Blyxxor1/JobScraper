import asyncio
import logging
import os
from pathlib import Path

from dotenv import load_dotenv
from telegram import BotCommand
from telegram.ext import Application, CallbackQueryHandler, CommandHandler, MessageHandler, filters

from bot import cancel_search, handle_callback, handle_error, handle_search_text, search, show_filters, start
from db import check_schema
from job_service import service

logger = logging.getLogger(__name__)


async def refresh_loop(application):
    while True:
        await asyncio.sleep(3600)
        try:
            await asyncio.to_thread(service.refresh_recent)
        except Exception as error:
            logger.warning("Background refresh failed: %s", type(error).__name__)


async def post_init(application):
    await application.bot.set_my_commands([
        BotCommand("start", "Головне меню"),
        BotCommand("search", "Пошук: /search python"),
        BotCommand("filters", "Фільтри пошуку"),
        BotCommand("cancel", "Скасувати введення"),
    ])
    application.bot_data["refresh_task"] = asyncio.create_task(refresh_loop(application))


async def post_stop(application):
    task = application.bot_data.get("refresh_task")
    if task:
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass


def main():
    load_dotenv(Path(__file__).with_name(".env"), interpolate=False)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("telegram").setLevel(logging.WARNING)
    try:
        check_schema()
    except Exception as error:
        if isinstance(error, RuntimeError):
            print(error)
        else:
            print(f"PostgreSQL: {type(error).__name__}. Перевір підключення та database/schema.sql.")
        return

    application = (
        Application.builder()
        .token(os.environ["TELEGRAM_BOT_TOKEN"])
        .connect_timeout(20)
        .read_timeout(30)
        .get_updates_connect_timeout(20)
        .concurrent_updates(8)
        .post_init(post_init)
        .post_stop(post_stop)
        .build()
    )
    private = filters.ChatType.PRIVATE
    application.add_handler(CommandHandler("start", start, filters=private))
    application.add_handler(CommandHandler("search", search, filters=private))
    application.add_handler(CommandHandler("filters", show_filters, filters=private))
    application.add_handler(CommandHandler("cancel", cancel_search, filters=private))
    application.add_handler(CallbackQueryHandler(handle_callback, pattern=r"^jobs:"))
    application.add_handler(MessageHandler(private & filters.TEXT & ~filters.COMMAND, handle_search_text))
    application.add_error_handler(handle_error)
    logger.info("Starting job bot")
    application.run_polling(bootstrap_retries=3)


if __name__ == "__main__":
    main()
