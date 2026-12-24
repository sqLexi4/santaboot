"""Telegram-бот «Тайный Санта» с кнопками.

Зависимости: requirements.txt    Запуск: python santa_bot.py
"""
import json
import logging
import os
import random
import secrets
from html import escape
from pathlib import Path

from telegram import (InlineKeyboardButton, InlineKeyboardMarkup,
                      ReplyKeyboardMarkup, Update)
from telegram.error import TelegramError
from telegram.ext import (Application, CallbackQueryHandler, CommandHandler,
                          ContextTypes, MessageHandler, filters)

TOKEN = os.environ.get("BOT_TOKEN", "9189691489:AAGU1X_w6nXf3tpcTesnPizdcB0F1Sjp354")
DATA_FILE = Path(__file__).with_name("santa_data.json")

NEW, WISH, PLAYERS, GIFT = "🎄 Создать игру", "📝 Пожелания", "👥 Участники", "🎁 Кому дарю"
DRAW, LINK, LEAVE, DELETE = "🎲 Жеребьёвка", "🔗 Ссылка", "🚪 Выйти", "🗑 Удалить игру"
HELP_BTN, BACK = "❓ Помощь", "❌ Отмена"

HELP = (
    "🎅 <b>Тайный Санта</b>\n\n"
    "1. Организатор нажимает «Создать игру» и пересылает ссылку.\n"
    "2. Участники переходят по ссылке и пишут пожелания.\n"
    "3. Организатор нажимает «Жеребьёвка» (минимум 3 человека).\n\n"
    "Кнопки относятся к последней игре, в которую вы вошли."
)


def load():
    if DATA_FILE.exists():
        return json.loads(DATA_FILE.read_text(encoding="utf-8"))
    return {"games": {}, "current": {}}


def save():
    tmp = DATA_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(db, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(DATA_FILE)


db = load()


def current_game(user_id):
    code = db["current"].get(str(user_id))
    game = db["games"].get(code)
    if game and str(user_id) in game["players"]:
        return code, game
    return None, None


def menu(user_id):
    _, game = current_game(user_id)
    rows = []
    if game:
        rows = [[WISH, PLAYERS], [GIFT, LINK]]
        if game["owner"] == str(user_id):
            rows.append([DELETE] if game["pairs"] else [DRAW, DELETE])
        elif not game["pairs"]:
            rows.append([LEAVE])
    rows.append([NEW, HELP_BTN])
    return ReplyKeyboardMarkup(rows, resize_keyboard=True)


async def reply(update, text, markup=None):
    await update.effective_message.reply_text(
        text, parse_mode="HTML",
        reply_markup=markup or menu(update.effective_user.id))


async def send(context, user_id, text):
    try:
        await context.bot.send_message(int(user_id), text, parse_mode="HTML",
                                       reply_markup=menu(user_id))
        return True
    except TelegramError as e:
        logging.warning("Не доставлено %s: %s", user_id, e)
        return False


def join(code, user):
    uid = str(user.id)
    name = escape(user.full_name)
    if user.username:
        name += f" (@{user.username})"
    db["games"][code]["players"].setdefault(uid, {"name": name, "wish": ""})
    db["current"][uid] = code
    save()


def target_text(game, user_id):
    target = game["players"][game["pairs"][str(user_id)]]
    wish = target["wish"] or "пока не указаны"
    return (
        f"🎁 Игра «{game['title']}»\n"
        f"Вы дарите подарок: <b>{target['name']}</b>\n"
        f"Пожелания: {wish}\n\nНикому не говорите 🤫"
    )


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.args:
        return await reply(update, HELP)
    code = context.args[0]
    game = db["games"].get(code)
    user = update.effective_user
    if not game:
        return await reply(update, "Игра не найдена. Попросите новую ссылку.")
    if game["pairs"] and str(user.id) not in game["players"]:
        return await reply(update, "Жеребьёвка уже прошла, присоединиться нельзя.")
    is_new = str(user.id) not in game["players"]
    join(code, user)
    await reply(update, f"Вы в игре «{game['title']}» 🎄\nНажмите «Пожелания», чтобы подсказать Санте.")
    if is_new:
        await send(context, game["owner"],
                   f"➕ {game['players'][str(user.id)]['name']} в игре «{game['title']}»")


async def ask(update, context, state, question):
    context.user_data["await"] = state
    await reply(update, question, ReplyKeyboardMarkup([[BACK]], resize_keyboard=True))


async def newgame(update, context, title):
    title = escape(title[:100])
    code = secrets.token_urlsafe(6)
    user = update.effective_user
    db["games"][code] = {"title": title, "owner": str(user.id), "players": {}, "pairs": {}}
    join(code, user)
    await reply(update, f"Игра «{title}» создана!")
    await link(update, context)


async def link(update, context):
    code, game = current_game(update.effective_user.id)
    if not game:
        return await reply(update, "Вы пока не в игре.")
    await reply(update, f"Перешлите участникам ссылку на игру «{game['title']}»:\n"
                        f"https://t.me/{context.bot.username}?start={code}")


async def wish(update, context, text):
    uid = str(update.effective_user.id)
    _, game = current_game(uid)
    if not game:
        return await reply(update, "Вы пока не в игре.")
    game["players"][uid]["wish"] = escape(text[:500])
    save()
    await reply(update, "Пожелания сохранены ✅")
    for santa, target in game["pairs"].items():
        if target == uid:
            await send(context, santa, "✏️ Ваш получатель обновил пожелания.\n\n" + target_text(game, santa))


async def players(update: Update, context: ContextTypes.DEFAULT_TYPE):
    _, game = current_game(update.effective_user.id)
    if not game:
        return await reply(update, "Вы пока не в игре.")
    names = "\n".join(f"• {p['name']}" for p in game["players"].values())
    await reply(update, f"«{game['title']}», участников: {len(game['players'])}\n{names}")


async def draw(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid = str(update.effective_user.id)
    _, game = current_game(uid)
    if not game or game["owner"] != uid:
        return await reply(update, "Жеребьёвку запускает только организатор.")
    if game["pairs"]:
        return await reply(update, "Жеребьёвка уже проведена.")
    ids = list(game["players"])
    if len(ids) < 3:
        return await reply(update, "Нужно минимум 3 участника.")
    random.SystemRandom().shuffle(ids)
    # Каждый дарит следующему по кругу: никто не достанется сам себе
    game["pairs"] = {ids[i]: ids[(i + 1) % len(ids)] for i in range(len(ids))}
    save()
    failed = [game["players"][i]["name"] for i in ids
              if not await send(context, i, target_text(game, i))]
    result = "Жеребьёвка проведена 🎉"
    if failed:
        result += "\nНе получили сообщение (пусть нажмут «Кому дарю»):\n" + "\n".join(failed)
    await reply(update, result)


async def mygift(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    _, game = current_game(uid)
    if not game or not game["pairs"]:
        return await reply(update, "Жеребьёвки ещё не было или вы не в игре.")
    await reply(update, target_text(game, uid))


async def leave(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid = str(update.effective_user.id)
    _, game = current_game(uid)
    if not game:
        return await reply(update, "Вы пока не в игре.")
    if game["pairs"]:
        return await reply(update, "После жеребьёвки выйти нельзя.")
    if game["owner"] == uid:
        return await reply(update, "Вы организатор. Можно только удалить игру.")
    del game["players"][uid]
    save()
    await reply(update, "Вы вышли из игры.")


async def cancel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid = str(update.effective_user.id)
    code, game = current_game(uid)
    if not game or game["owner"] != uid:
        return await reply(update, "Удалить игру может только организатор.")
    del db["games"][code]
    save()
    for player in game["players"]:
        if player != uid:
            await send(context, player, f"Игра «{game['title']}» отменена.")
    await reply(update, "Игра удалена.")


async def confirm(update, action, question):
    code, game = current_game(update.effective_user.id)
    if not game:
        return await reply(update, "Вы пока не в игре.")
    await reply(update, f"{question} Игра «{game['title']}».", InlineKeyboardMarkup([[
        InlineKeyboardButton("✅ Да", callback_data=f"{action}:{code}"),
        InlineKeyboardButton("Нет", callback_data="no:")]]))


async def on_confirm(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    await query.edit_message_reply_markup(None)
    action, code = query.data.split(":", 1)
    if action == "no":
        return
    if code != current_game(query.from_user.id)[0]:
        return await reply(update, "Эта кнопка устарела.")
    await {"draw": draw, "leave": leave, "cancel": cancel}[action](update, context)


async def on_text(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.message.text.strip()
    state = context.user_data.pop("await", None)
    if text == BACK:
        return await reply(update, "Отменено.")
    if text == NEW:
        return await ask(update, context, "title", "Как назвать игру?")
    if text == WISH:
        if not current_game(update.effective_user.id)[1]:
            return await reply(update, "Вы пока не в игре.")
        return await ask(update, context, "wish", "Напишите, что хотели бы получить:")
    if text == PLAYERS:
        return await players(update, context)
    if text == GIFT:
        return await mygift(update, context)
    if text == LINK:
        return await link(update, context)
    if text == DRAW:
        return await confirm(update, "draw", "Провести жеребьёвку? Потом присоединиться будет нельзя.")
    if text == LEAVE:
        return await confirm(update, "leave", "Выйти из игры?")
    if text == DELETE:
        return await confirm(update, "cancel", "Удалить игру для всех?")
    if state == "title":
        return await newgame(update, context, text)
    if state == "wish":
        return await wish(update, context, text)
    await reply(update, HELP)


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    # Не пишем в лог URL запросов: в них есть токен
    logging.getLogger("httpx").setLevel(logging.WARNING)
    app = Application.builder().token(TOKEN).build()
    private = filters.ChatType.PRIVATE & filters.UpdateType.MESSAGE
    # /start нужен Telegram для запуска бота и ссылок-приглашений
    app.add_handler(CommandHandler("start", start, filters=private))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND & private, on_text))
    app.add_handler(CallbackQueryHandler(on_confirm))
    app.run_polling()


if __name__ == "__main__":
    main()
