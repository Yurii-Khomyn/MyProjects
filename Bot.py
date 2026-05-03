"""
Головний файл бота-нагадувалки.
Завантажує конфіг, ініціалізує БД, реєструє хендлери та запускає polling.
"""

import asyncio
import logging
import os
from functools import partial

from dotenv import load_dotenv
from aiogram import Bot, Dispatcher
from aiogram.types import BotCommand
from aiogram.fsm.storage.memory import MemoryStorage
from apscheduler.schedulers.asyncio import AsyncIOScheduler

from database import init_db
from handlers import router
from scheduler_jobs import check_reminders

# Завантажуємо змінні з .env
load_dotenv()
TOKEN = os.getenv("BOT_TOKEN")


async def main():
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    )

    # Ініціалізуємо базу даних
    await init_db()

    # Створюємо бота та диспетчер
    bot = Bot(token=TOKEN)
    dp = Dispatcher(storage=MemoryStorage())

    # Реєструємо роутер з хендлерами
    dp.include_router(router)

    # Запускаємо планувальник — перевірка нагадувань щохвилини
    scheduler = AsyncIOScheduler()
    scheduler.add_job(
        check_reminders,
        "interval",
        seconds=30,
        args=[bot],
    )
    scheduler.start()

    # Налаштовуємо меню бота
    commands = [
        BotCommand(command="start", description="Запустити/Перезапустити бота"),
        BotCommand(command="remind", description="Створити нове нагадування"),
        BotCommand(command="list", description="Мої активні нагадування"),
        BotCommand(command="help", description="Довідка та формати часу"),
    ]
    await bot.set_my_commands(commands)

    logging.info("🚀 Бот запущено!")

    # Починаємо слухати повідомлення
    try:
        await dp.start_polling(bot)
    finally:
        scheduler.shutdown()
        await bot.session.close()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("Бот зупинений користувачем")