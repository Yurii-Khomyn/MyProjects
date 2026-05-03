"""
Обробники команд бота та FSM-діалог для створення нагадувань.
"""

import re
from datetime import datetime, timedelta

from aiogram import Router, types, F
from aiogram.filters import Command, CommandObject
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import (
    InlineKeyboardMarkup,
    InlineKeyboardButton,
    CallbackQuery,
)

from database import add_reminder, get_reminders, delete_reminder

router = Router()


# ──────────────────────────── FSM States ────────────────────────────

class ReminderForm(StatesGroup):
    waiting_for_text = State()
    waiting_for_time = State()
    waiting_for_repeat = State()


# ──────────────────────────── /start ────────────────────────────────

@router.message(Command("start"))
async def cmd_start(message: types.Message):
    await message.answer(
        f"👋 Привіт, {message.from_user.full_name}!\n\n"
        "Я бот-нагадувалка. Ось що я вмію:\n\n"
        "📌 /remind — створити нагадування\n"
        "📋 /list — мої нагадування\n"
        "❌ /delete <номер> — видалити нагадування\n"
        "❓ /help — допомога"
    )


# ──────────────────────────── /help ─────────────────────────────────

@router.message(Command("help"))
async def cmd_help(message: types.Message):
    await message.answer(
        "📖 <b>Як створити нагадування:</b>\n\n"
        "1. Надішли /remind\n"
        "2. Напиши текст нагадування (наприклад: <i>Випити воду</i>)\n"
        "3. Вкажи час у будь-якому форматі:\n"
        "   • <code>25.02.2026 14:30</code>\n"
        "   • <code>14:30</code> — сьогодні (або завтра)\n"
        "   • <code>завтра о 9:00</code>\n"
        "   • <code>через 30 хвилин</code>\n"
        "   • <code>через дві години</code>\n"
        "   • <code>ще одну годину</code>\n"
        "   • <code>через півгодини</code>\n"
        "   • <code>годину</code> (= через 1 годину)\n"
        "4. Обери, чи потрібно повторювати\n\n"
        "📋 /list — переглянути активні нагадування\n"
        "❌ /delete 3 — видалити нагадування №3",
        parse_mode="HTML",
    )


# ──────────────────────────── /remind (FSM) ─────────────────────────

@router.message(Command("remind"))
async def cmd_remind(message: types.Message, state: FSMContext):
    await state.set_state(ReminderForm.waiting_for_text)
    await message.answer("✏️ Що потрібно нагадати?")


@router.message(ReminderForm.waiting_for_text)
async def process_text(message: types.Message, state: FSMContext):
    await state.update_data(text=message.text)
    await state.set_state(ReminderForm.waiting_for_time)

    await message.answer(
        "⏰ Коли нагадати?\n\n"
        "Приклади:\n"
        "• <code>через 15 хвилин</code>\n"
        "• <code>завтра о 14 годині</code>\n"
        "• <code>через 14 годин</code>\n"
        "• <code>через 1 місяць</code>\n"
        "• <code>через 1 рік</code>",
        parse_mode="HTML",
    )


# ──── Словник: українські числівники → числа ────

WORD_TO_NUM: dict[str, float] = {
    # 1
    "один": 1, "одна": 1, "одну": 1, "одного": 1, "одній": 1, "одне": 1, "одної": 1,
    # 2
    "два": 2, "дві": 2, "двох": 2, "двом": 2,
    # 3
    "три": 3, "трьох": 3, "трьом": 3,
    # 4
    "чотири": 4, "чотирьох": 4,
    # 5-9
    "п'ять": 5, "пять": 5, "п'яти": 5, "пяти": 5,
    "шість": 6, "шести": 6,
    "сім": 7, "семи": 7,
    "вісім": 8, "восьми": 8,
    "дев'ять": 9, "девять": 9, "дев'яти": 9, "девяти": 9,
    # 10-19
    "десять": 10, "десяти": 10,
    "одинадцять": 11, "дванадцять": 12, "тринадцять": 13,
    "чотирнадцять": 14,
    "п'ятнадцять": 15, "пятнадцять": 15,
    "шістнадцять": 16, "сімнадцять": 17,
    "вісімнадцять": 18,
    "дев'ятнадцять": 19, "девятнадцять": 19,
    # Десятки
    "двадцять": 20, "тридцять": 30, "сорок": 40,
    "п'ятдесят": 50, "пятдесят": 50, "шістдесят": 60,
    # Спеціальні
    "пів": 0.5, "півтори": 1.5, "півтора": 1.5,
}

# Регулярні вирази для одиниць часу (всі граматичні форми)
_MINUTE_RE = re.compile(r"хвилин[уиіа]?|хв\.?")
_HOUR_RE   = re.compile(r"годин[уиіа]?|год\.?")
_DAY_RE    = re.compile(r"дн(?:ів|і|ень)|день|доб[уи]?")
_WEEK_RE   = re.compile(r"тижн(?:ів|і|ень)|тиждень")
_MONTH_RE  = re.compile(r"місяц(?:ів|і|я|ь)")
_YEAR_RE   = re.compile(r"рок(?:ів|и|у)|рік")


def _parse_number_token(token: str) -> float | None:
    """Перетворює токен (цифра або слово) на число."""
    # Спочатку пробуємо як число
    try:
        return float(token)
    except ValueError:
        pass
    return WORD_TO_NUM.get(token)


def _extract_relative_delta(text: str) -> timedelta | None:
    """
    Розбирає відносний час з тексту.
    Підтримує:
      - через 30 хвилин / ще 2 години / за 5 хв
      - через дві години / через одну годину / ще годину
      - дві години 30 хвилин  (складений вираз)
      - через півгодини / через пів години / через півтори години
      - годину / хвилину  (без префікса та числа = 1)
    """
    # Прибираємо префікс
    text = re.sub(r"^(через|ще|за)\s+", "", text)

    # Спеціальні злиті форми
    text = text.replace("півгодини", "пів години")
    text = text.replace("півхвилини", "пів хвилини")
    text = text.replace("півмісяця", "пів місяця")
    text = text.replace("півроку", "пів року")

    tokens = text.split()
    total = timedelta()
    i = 0
    matched_any = False

    while i < len(tokens):
        token = tokens[i]

        # Спробуємо розпізнати число
        num = _parse_number_token(token)

        if num is not None:
            # Число знайдено — наступний токен має бути одиницею часу
            i += 1
            # Складені числівники: "двадцять п'ять" → 25
            while i < len(tokens):
                next_num = _parse_number_token(tokens[i])
                if next_num is not None and next_num < num:
                    num += next_num
                    i += 1
                else:
                    break

            if i < len(tokens):
                unit_token = tokens[i]
                if _MINUTE_RE.fullmatch(unit_token):
                    total += timedelta(minutes=num)
                    matched_any = True
                elif _HOUR_RE.fullmatch(unit_token):
                    total += timedelta(hours=num)
                    matched_any = True
                elif _DAY_RE.fullmatch(unit_token):
                    total += timedelta(days=num)
                    matched_any = True
                elif _WEEK_RE.fullmatch(unit_token):
                    total += timedelta(weeks=num)
                    matched_any = True
                elif _MONTH_RE.fullmatch(unit_token):
                    total += timedelta(days=30 * num)
                    matched_any = True
                elif _YEAR_RE.fullmatch(unit_token):
                    total += timedelta(days=365 * num)
                    matched_any = True
                i += 1
            else:
                # Число без одиниці — ігноруємо
                break
        else:
            # Токен не число — може бути одиниця часу без числа (= 1)
            if _MINUTE_RE.fullmatch(token):
                total += timedelta(minutes=1)
                matched_any = True
            elif _HOUR_RE.fullmatch(token):
                total += timedelta(hours=1)
                matched_any = True
            elif _DAY_RE.fullmatch(token):
                total += timedelta(days=1)
                matched_any = True
            elif _WEEK_RE.fullmatch(token):
                total += timedelta(weeks=1)
                matched_any = True
            elif _MONTH_RE.fullmatch(token):
                total += timedelta(days=30)
                matched_any = True
            elif _YEAR_RE.fullmatch(token):
                total += timedelta(days=365)
                matched_any = True
            i += 1

    return total if matched_any and total > timedelta() else None


def parse_time(text: str) -> datetime | None:
    """
    Парсить час з тексту користувача.

    Підтримує:
      - Абсолютний: "25.02.2026 14:30"
      - Тільки час: "14:30"
      - Завтра: "завтра 14:30", "завтра о 14:30"
      - Відносний з цифрами: "через 30 хвилин", "за 2 год"
      - Відносний зі словами: "через дві години", "ще одну годину"
      - Складений: "через 2 години 30 хвилин"
      - Спеціальний: "через півгодини", "через півтори години"
      - Голі одиниці: "годину", "хвилину" (= через 1 ...)
    """
    text = text.strip().lower()

    # 1. Абсолютний час: "ДД.ММ.РРРР ГГ:ХХ"
    try:
        return datetime.strptime(text, "%d.%m.%Y %H:%M")
    except ValueError:
        pass

    # 2. "завтра [о] ГГ:ХХ"
    m = re.match(r"завтра\s+(?:о\s+)?(\d{1,2})[:\.](\d{2})", text)
    if m:
        now = datetime.now()
        tomorrow = now + timedelta(days=1)
        return tomorrow.replace(
            hour=int(m.group(1)), minute=int(m.group(2)), second=0, microsecond=0
        )

    # 3. Тільки час сьогодні: "ГГ:ХХ" або "о ГГ:ХХ"
    m = re.match(r"(?:о\s+)?(\d{1,2})[:\.](\d{2})$", text)
    if m:
        now = datetime.now()
        result = now.replace(
            hour=int(m.group(1)), minute=int(m.group(2)), second=0, microsecond=0
        )
        if result <= now:
            result += timedelta(days=1)
        return result

    # 4. Відносний час (найширший парсер)
    delta = _extract_relative_delta(text)
    if delta:
        return datetime.now() + delta

    return None


@router.message(ReminderForm.waiting_for_time)
async def process_time(message: types.Message, state: FSMContext):
    remind_at = parse_time(message.text)
    if remind_at is None:
        await message.answer(
            "❌ Не вдалося розпізнати час. Спробуй ще раз:\n"
            "• <code>через 15 хвилин</code>\n"
            "• <code>через 2 години</code>\n"
            "• <code>завтра о 14 годині</code>\n"
            "• <code>через 14 годин</code>\n"
            "• <code>через 1 місяць</code>\n"
            "• <code>через 2 місяці</code>\n"
            "• <code>через 1 рік</code>",
            parse_mode="HTML",
        )
        return

    if remind_at <= datetime.now():
        await message.answer("❌ Цей час вже минув. Вкажи час у майбутньому.")
        return

    await state.update_data(remind_at=remind_at)
    await state.set_state(ReminderForm.waiting_for_repeat)

    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="🔂 Одноразово", callback_data="repeat_none"),
        ],
        [
            InlineKeyboardButton(text="Пн", callback_data="repeat_day_0"),
            InlineKeyboardButton(text="Вт", callback_data="repeat_day_1"),
            InlineKeyboardButton(text="Ср", callback_data="repeat_day_2"),
            InlineKeyboardButton(text="Чт", callback_data="repeat_day_3"),
            InlineKeyboardButton(text="Пт", callback_data="repeat_day_4"),
            InlineKeyboardButton(text="Сб", callback_data="repeat_day_5"),
            InlineKeyboardButton(text="Нд", callback_data="repeat_day_6"),
        ],
        [
            InlineKeyboardButton(text="📅 Щодня", callback_data="repeat_daily"),
            InlineKeyboardButton(text="📆 Щотижня", callback_data="repeat_weekly"),
        ],
        [
            InlineKeyboardButton(text="🔙 Змінити час", callback_data="change_time"),
            InlineKeyboardButton(text="❌ Скасувати", callback_data="cancel"),
        ],
    ])
    await message.answer(
        f"✅ Час прийнято: <b>{remind_at.strftime('%d.%m.%Y %H:%M')}</b>\n\n"
        "🔁 Повторювати?",
        reply_markup=keyboard,
        parse_mode="HTML"
    )


@router.callback_query(F.data == "change_time", ReminderForm.waiting_for_repeat)
async def process_change_time(callback: CallbackQuery, state: FSMContext):
    await state.set_state(ReminderForm.waiting_for_time)
    
    msg = (
        "⏰ <b>Зміна часу</b>\n\n"
        "Напиши новий час, коли нагадати:\n"
        "• <code> 15 хвилин</code>\n"
        "• <code> 2 години</code>\n"
        "• <code>завтра о 14:00</code>\n"
        "• <code> 1 місяць</code>\n"
        "• <code> 2 місяці</code>\n"
        "• <code> 1 рік</code>"
    )
    
    await callback.message.edit_text(msg, parse_mode="HTML")
    await callback.answer()


@router.callback_query(F.data == "cancel")
async def process_cancel_callback(callback: CallbackQuery, state: FSMContext):
    await state.clear()
    await callback.message.edit_text("❌ Створення нагадування скасовано.")
    await callback.answer()


@router.message(Command("cancel"))
@router.message(F.text.casefold() == "скасувати")
async def cmd_cancel(message: types.Message, state: FSMContext):
    curr_state = await state.get_state()
    if curr_state is None:
        return
    await state.clear()
    await message.answer("❌ Створення нагадування скасовано.", reply_markup=types.ReplyKeyboardRemove())


@router.callback_query(F.data.startswith("repeat_"), ReminderForm.waiting_for_repeat)
async def process_repeat(callback: CallbackQuery, state: FSMContext):
    data = await state.get_data()
    
    if callback.data.startswith("repeat_day_"):
        # Користувач вибрав конкретний день тижня (0 = Пн, ..., 6 = Нд)
        target_weekday = int(callback.data.split("_")[2])
        remind_at = data["remind_at"]
        
        # Обчислюємо найближчий обраний день тижня
        days_ahead = target_weekday - remind_at.weekday()
        if days_ahead < 0:
            days_ahead += 7
        
        # Якщо час вже минув (або це той же день, але час в минулому відносно зараз), переносимо на наступний тиждень
        first_date = remind_at + timedelta(days=days_ahead)
        if days_ahead == 0 and first_date <= datetime.now():
            first_date += timedelta(days=7)
            
        data["remind_at"] = first_date
        repeat = "weekly"
        
        weekdays_names = ["щопонеділка", "щовівторка", "щосереди", "щочетверга", "щоп'ятниці", "щосуботи", "щонеділі"]
        repeat_label = weekdays_names[target_weekday]
    else:
        repeat_map = {
            "repeat_none": None,
            "repeat_daily": "daily",
            "repeat_weekly": "weekly",
        }
        repeat = repeat_map.get(callback.data)

        repeat_label = {
            None: "одноразово",
            "daily": "щодня",
            "weekly": "щотижня",
        }[repeat]

    reminder_id = await add_reminder(
        user_id=callback.from_user.id,
        text=data["text"],
        remind_at=data["remind_at"],
        repeat=repeat,
    )
    await state.clear()

    await callback.message.edit_text(
        f"✅ Нагадування #{reminder_id} створено!\n\n"
        f"📌 <b>{data['text']}</b>\n"
        f"⏰ {data['remind_at'].strftime('%d.%m.%Y %H:%M')}\n"
        f"🔁 {repeat_label}",
        parse_mode="HTML",
    )
    await callback.answer()


# ──────────────────────────── /list ──────────────────────────────────

@router.message(Command("list"))
async def cmd_list(message: types.Message):
    reminders = await get_reminders(message.from_user.id)
    if not reminders:
        await message.answer("📭 У тебе немає активних нагадувань.")
        return

    await message.answer("📋 <b>Твої нагадування:</b>", parse_mode="HTML")
    
    for r in reminders:
        remind_time = datetime.fromisoformat(r["remind_at"]).strftime("%d.%m.%Y %H:%M")
        
        repeat_label = ""
        if r["repeat"]:
            if r["repeat"] == "daily":
                repeat_label = " 🔁 щодня"
            elif r["repeat"] == "weekly":
                # Спробуємо визначити день тижня для коректного відображення, якщо це можливо
                # Але оскільки в базі просто "weekly", напишемо просто "щотижня"
                repeat_label = " 🔁 щотижня"

        text = f"<b>#{r['id']}</b> — {r['text']}\n⏰ {remind_time}{repeat_label}"
        
        keyboard = InlineKeyboardMarkup(inline_keyboard=[
            [
                InlineKeyboardButton(text="❌ Скасувати", callback_data=f"del_rem_{r['id']}"),
            ]
        ])
        
        await message.answer(text, reply_markup=keyboard, parse_mode="HTML")


@router.callback_query(F.data.startswith("del_rem_"))
async def process_delete_reminder_inline(callback: CallbackQuery):
    reminder_id = int(callback.data.split("_")[2])
    success = await delete_reminder(reminder_id, callback.from_user.id)
    
    if success:
        await callback.message.edit_text(
            f"<s>{callback.message.html_text}</s>\n\n✅ <i>Скасовано</i>", 
            parse_mode="HTML"
        )
    else:
        await callback.answer("❌ Нагадування не знайдено або вже видалено.", show_alert=True)
    
    await callback.answer()


# ──────────────────────────── /delete ────────────────────────────────

@router.message(Command("delete"))
async def cmd_delete(message: types.Message, command: CommandObject):
    if not command.args or not command.args.strip().isdigit():
        await message.answer("❌ Вкажи номер нагадування: /delete <номер>\nНаприклад: /delete 3")
        return

    reminder_id = int(command.args.strip())
    success = await delete_reminder(reminder_id, message.from_user.id)
    if success:
        await message.answer(f"✅ Нагадування #{reminder_id} видалено.")
    else:
        await message.answer(f"❌ Нагадування #{reminder_id} не знайдено або вже видалено.")
