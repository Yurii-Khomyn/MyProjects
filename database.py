"""
Модуль роботи з базою даних (SQLite через aiosqlite).
Зберігає нагадування користувачів.
"""

import aiosqlite
from datetime import datetime, timedelta
from pathlib import Path

DB_PATH = Path(__file__).parent / "reminders.db"


async def init_db():
    """Створює таблицю reminders, якщо вона ще не існує."""
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("""
            CREATE TABLE IF NOT EXISTS reminders (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id     INTEGER NOT NULL,
                text        TEXT    NOT NULL,
                remind_at   TEXT    NOT NULL,
                repeat      TEXT,
                created_at  TEXT    NOT NULL,
                is_active   INTEGER NOT NULL DEFAULT 1
            )
        """)
        await db.commit()


async def add_reminder(user_id: int, text: str, remind_at: datetime,
                       repeat: str | None = None) -> int:
    """Додає нове нагадування і повертає його ID."""
    async with aiosqlite.connect(DB_PATH) as db:
        cursor = await db.execute(
            """INSERT INTO reminders (user_id, text, remind_at, repeat, created_at, is_active)
               VALUES (?, ?, ?, ?, ?, 1)""",
            (user_id, text, remind_at.isoformat(), repeat,
             datetime.now().isoformat()),
        )
        await db.commit()
        return cursor.lastrowid


async def get_reminders(user_id: int) -> list[dict]:
    """Повертає список активних нагадувань користувача."""
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        cursor = await db.execute(
            "SELECT * FROM reminders WHERE user_id = ? AND is_active = 1 ORDER BY remind_at",
            (user_id,),
        )
        rows = await cursor.fetchall()
        return [dict(row) for row in rows]


async def delete_reminder(reminder_id: int, user_id: int) -> bool:
    """Видаляє (деактивує) нагадування. Повертає True, якщо знайдено."""
    async with aiosqlite.connect(DB_PATH) as db:
        cursor = await db.execute(
            "UPDATE reminders SET is_active = 0 WHERE id = ? AND user_id = ? AND is_active = 1",
            (reminder_id, user_id),
        )
        await db.commit()
        return cursor.rowcount > 0


async def get_pending_reminders() -> list[dict]:
    """Повертає нагадування, час яких настав (remind_at <= зараз)."""
    now = datetime.now().isoformat()
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        cursor = await db.execute(
            "SELECT * FROM reminders WHERE remind_at <= ? AND is_active = 1",
            (now,),
        )
        rows = await cursor.fetchall()
        return [dict(row) for row in rows]


async def deactivate_reminder(reminder_id: int):
    """Деактивує одноразове нагадування після надсилання."""
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "UPDATE reminders SET is_active = 0 WHERE id = ?",
            (reminder_id,),
        )
        await db.commit()


async def reschedule_reminder(reminder_id: int, new_remind_at: datetime):
    """Оновлює час наступного спрацювання для повторюваного нагадування."""
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "UPDATE reminders SET remind_at = ? WHERE id = ?",
            (new_remind_at.isoformat(), reminder_id),
        )
        await db.commit()
