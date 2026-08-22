import json
import os
import telebot
from telebot import types

# ============ НАСТРОЙКИ ============
BOT_TOKEN = os.environ.get("BOT_TOKEN", "ВСТАВЬТЕ_СЮДА_ТОКЕН")
print(f"DEBUG: токен получен, длина={len(BOT_TOKEN)}, начало={BOT_TOKEN[:5]!r}, конец={BOT_TOKEN[-5:]!r}")

# Если хотите ограничить бота только своей компанией — впишите сюда
# Telegram user_id всех, кому можно пользоваться ботом. Оставьте [] чтобы не ограничивать.
ALLOWED_USER_IDS = []  # например: [123456789, 987654321]

bot = telebot.TeleBot(BOT_TOKEN)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_FILE = os.path.join(BASE_DIR, "data.json")
PEOPLE_FILE = os.path.join(BASE_DIR, "people.json")
DEBTS_FILE = os.path.join(BASE_DIR, "debts.json")


def load_json(path, default):
    if not os.path.exists(path):
        return default
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def save_json(path, data):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def access_allowed(message):
    if not ALLOWED_USER_IDS:
        return True
    return message.from_user.id in ALLOWED_USER_IDS


# ============ ГЛАВНОЕ МЕНЮ ============

MAIN_MENU = [
    ("address", "🏠 Адрес в Париже"),
    ("days", "📅 Дни поездки"),
    ("tickets", "🎫 Билеты, купленные заранее"),
    ("transport", "🚇 Транспорт"),
    ("food", "🍽 Еда"),
    ("weather_good", "☀️ Погода хорошая"),
    ("weather_bad", "🌧 Погода плохая"),
    ("flea_markets", "🧺 Барахолки"),
    ("person_veronika", "👤 Веронике"),
    ("person_vlada", "👤 Владе"),
    ("debts", "💰 Кто кому сколько должен"),
    ("emergency", "🆘 Экстренные контакты"),
]


def main_menu_markup():
    markup = types.InlineKeyboardMarkup(row_width=1)
    for key, label in MAIN_MENU:
        markup.add(types.InlineKeyboardButton(label, callback_data=f"menu:{key}"))
    return markup


def back_button(target="main"):
    markup = types.InlineKeyboardMarkup()
    markup.add(types.InlineKeyboardButton("⬅️ Назад", callback_data=f"back:{target}"))
    return markup


@bot.message_handler(commands=["start"])
def start(message):
    if not access_allowed(message):
        bot.send_message(message.chat.id, "Извините, этот бот приватный.")
        return
    bot.send_message(
        message.chat.id,
        "Привет! Это путеводитель по поездке в Париж 🇫🇷\nВыберите раздел:",
        reply_markup=main_menu_markup(),
    )


# ============ ОТПРАВКА КАРТОЧКИ КОНТЕНТА ============

def send_card(chat_id, item, back_target="main", extra_buttons=None):
    """item: dict с полями title/text/photo_url/map_url"""
    markup = types.InlineKeyboardMarkup(row_width=1)
    if extra_buttons:
        for label, cb in extra_buttons:
            markup.add(types.InlineKeyboardButton(label, callback_data=cb))
    if item.get("map_url"):
        markup.add(types.InlineKeyboardButton("📍 На карте", url=item["map_url"]))
    markup.add(types.InlineKeyboardButton("⬅️ Назад", callback_data=f"back:{back_target}"))

    text = f"*{item['title']}*\n\n{item.get('text', '')}"

    if item.get("photo_url"):
        bot.send_photo(chat_id, item["photo_url"], caption=text, reply_markup=markup, parse_mode="Markdown")
    else:
        bot.send_message(chat_id, text, reply_markup=markup, parse_mode="Markdown")


# ============ ДНИ ПОЕЗДКИ (подменю) ============

def days_menu_markup(data):
    markup = types.InlineKeyboardMarkup(row_width=1)
    for day_key, day in data["days"].items():
        markup.add(types.InlineKeyboardButton(day["title"], callback_data=f"day:{day_key}"))
    markup.add(types.InlineKeyboardButton("⬅️ Назад", callback_data="back:main"))
    return markup


# ============ ПОДРАЗДЕЛЫ ВЕРОНИКА/ВЛАДА ============

def person_menu_markup(person_key, person):
    markup = types.InlineKeyboardMarkup(row_width=1)
    for sub_key, sub in person["subsections"].items():
        markup.add(
            types.InlineKeyboardButton(sub["title"], callback_data=f"person_sub:{person_key}:{sub_key}")
        )
    markup.add(types.InlineKeyboardButton("⬅️ Назад", callback_data="back:main"))
    return markup


# ============ ДОЛГИ ============
# Формат записи: {"from": "Имя", "to": "Имя", "amount": 12.5, "note": "такси"}

def debts_menu_markup():
    markup = types.InlineKeyboardMarkup(row_width=1)
    markup.add(types.InlineKeyboardButton("📋 Показать список", callback_data="debts:list"))
    markup.add(types.InlineKeyboardButton("➕ Добавить долг", callback_data="debts:add"))
    markup.add(types.InlineKeyboardButton("🧹 Очистить всё", callback_data="debts:clear"))
    markup.add(types.InlineKeyboardButton("⬅️ Назад", callback_data="back:main"))
    return markup


def format_debts(debts):
    if not debts:
        return "Пока никто никому не должен 🎉"
    lines = []
    for d in debts:
        note = f" ({d['note']})" if d.get("note") else ""
        lines.append(f"• {d['from']} → {d['to']}: {d['amount']}€{note}")
    return "\n".join(lines)


# Состояние ожидания ввода долга: {user_id: True}
awaiting_debt_input = {}


@bot.callback_query_handler(func=lambda call: True)
def callback_handler(call):
    if not access_allowed(call.message):
        bot.answer_callback_query(call.id, "Доступ ограничен")
        return

    data = load_json(DATA_FILE, {})
    people = load_json(PEOPLE_FILE, {})
    chat_id = call.message.chat.id
    msg_id = call.message.message_id

    parts = call.data.split(":")
    action = parts[0]

    try:
        if action == "menu":
            key = parts[1]

            if key == "days":
                bot.edit_message_text(
                    "📅 Выберите день:", chat_id, msg_id, reply_markup=days_menu_markup(data)
                )
            elif key == "debts":
                bot.edit_message_text(
                    "💰 Учёт долгов:", chat_id, msg_id, reply_markup=debts_menu_markup()
                )
            elif key.startswith("person_"):
                person_key = key.replace("person_", "")
                person = people.get(person_key)
                if person:
                    bot.edit_message_text(
                        person["title"], chat_id, msg_id, reply_markup=person_menu_markup(person_key, person)
                    )
            elif key in data:
                bot.delete_message(chat_id, msg_id)
                send_card(chat_id, data[key])

        elif action == "day":
            day = data["days"][parts[1]]
            bot.delete_message(chat_id, msg_id)
            send_card(chat_id, day, back_target="main")

        elif action == "person_sub":
            person_key, sub_key = parts[1], parts[2]
            sub = people[person_key]["subsections"][sub_key]
            bot.delete_message(chat_id, msg_id)
            send_card(chat_id, sub, back_target="main")

        elif action == "debts":
            sub = parts[1]
            debts = load_json(DEBTS_FILE, [])
            if sub == "list":
                bot.edit_message_text(
                    format_debts(debts), chat_id, msg_id, reply_markup=debts_menu_markup()
                )
            elif sub == "add":
                awaiting_debt_input[call.from_user.id] = chat_id
                bot.edit_message_text(
                    "Напишите долг в формате:\n`Имя1 -> Имя2 сумма заметка`\n\n"
                    "Например: `Вероника -> Влада 15 такси`",
                    chat_id, msg_id, parse_mode="Markdown", reply_markup=back_button("main")
                )
            elif sub == "clear":
                save_json(DEBTS_FILE, [])
                bot.edit_message_text(
                    "Список очищен ✅", chat_id, msg_id, reply_markup=debts_menu_markup()
                )

        elif action == "back":
            target = parts[1]
            if target == "main":
                bot.edit_message_text(
                    "Выберите раздел:", chat_id, msg_id, reply_markup=main_menu_markup()
                )

        bot.answer_callback_query(call.id)
    except Exception as e:
        bot.answer_callback_query(call.id, "Ошибка, попробуйте ещё раз")
        print(f"Callback error: {e}")


# ============ ПРИЁМ ТЕКСТА ДЛЯ ДОБАВЛЕНИЯ ДОЛГА ============

@bot.message_handler(func=lambda m: m.from_user.id in awaiting_debt_input)
def handle_debt_input(message):
    awaiting_debt_input.pop(message.from_user.id, None)
    try:
        # Формат: Имя1 -> Имя2 сумма заметка
        left, rest = message.text.split("->")
        from_name = left.strip()
        rest_parts = rest.strip().split(maxsplit=2)
        to_name = rest_parts[0]
        amount = float(rest_parts[1].replace(",", "."))
        note = rest_parts[2] if len(rest_parts) > 2 else ""

        debts = load_json(DEBTS_FILE, [])
        debts.append({"from": from_name, "to": to_name, "amount": amount, "note": note})
        save_json(DEBTS_FILE, debts)

        bot.send_message(
            message.chat.id,
            f"Добавлено: {from_name} → {to_name}: {amount}€" + (f" ({note})" if note else ""),
            reply_markup=debts_menu_markup(),
        )
    except Exception:
        bot.send_message(
            message.chat.id,
            "Не получилось разобрать формат. Пример:\n`Вероника -> Влада 15 такси`",
            parse_mode="Markdown",
        )


if __name__ == "__main__":
    print("Бот запущен...")
    bot.infinity_polling()
