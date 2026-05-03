"""
Фонові завдання планувальника (APScheduler).
Щохвилинна перевірка нагадувань та їх розсилка.
"""

import logging
from datetime import datetime, timedelta

from aiogram import Bot

from database import get_pending_reminders, deactivate_reminder, reschedule_reminder

logger = logging.getLogger(__name__)


def calculate_next_time(current: datetime, repeat: str) -> datetime:
    """Обчислює наступний час для повторюваного нагадування."""
    if repeat == "daily":
        return current + timedelta(days=1)
    elif repeat == "weekly":
        return current + timedelta(weeks=1)
    elif repeat and repeat.startswith("custom_minutes:"):
        minutes = int(repeat.split(":")[1])
        return current + timedelta(minutes=minutes)
    return current + timedelta(days=1)


async def check_reminders(bot: Bot):
    """
    Перевіряє БД на нагадування, час яких настав,
    надсилає повідомлення та оновлює / деактивує запис.
    """
    try:
        reminders = await get_pending_reminders()
        for r in reminders:
            try:
                await bot.send_message(
                    r["user_id"],
                    f"🔔 <b>Нагадування!</b>\n\n{r['text']}",
                    parse_mode="HTML",
                )

                if r["repeat"]:
                    current_time = datetime.fromisoformat(r["remind_at"])
                    next_time = calculate_next_time(current_time, r["repeat"])
                    # Якщо next_time вже в минулому — зсуваємо далі
                    while next_time <= datetime.now():
                        next_time = calculate_next_time(next_time, r["repeat"])
                    await reschedule_reminder(r["id"], next_time)
                    logger.info(
                        f"Reminder #{r['id']} rescheduled to {next_time.isoformat()}"
                    )
                else:
                    await deactivate_reminder(r["id"])
                    logger.info(f"Reminder #{r['id']} deactivated (one-time)")

            except Exception as e:
                logger.error(f"Error sending reminder #{r['id']}: {e}")

    except Exception as e:
        logger.error(f"Error in check_reminders job: {e}")
