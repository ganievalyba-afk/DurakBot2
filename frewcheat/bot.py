import asyncio
import logging
import os
import secrets
import string
import sys
import threading
from datetime import datetime, timedelta, timezone

import psycopg
from psycopg.rows import dict_row
from telegram import (
    Bot, Update, ReplyKeyboardMarkup, InlineKeyboardMarkup,
    InlineKeyboardButton, LabeledPrice
)
from telegram.ext import (
    Application, CommandHandler, CallbackQueryHandler, MessageHandler,
    PreCheckoutQueryHandler, ContextTypes, TypeHandler, filters
)

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
# HTTPX logs full request URLs, which include the Telegram bot token. Never log them.
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)
logger = logging.getLogger("frewcheat")

TOKEN = os.environ["BOT_TOKEN"]
DATABASE_URL = os.environ["DATABASE_URL"]
ADMIN_IDS = {int(x) for x in os.getenv("ADMIN_IDS", "").split(",") if x.strip()}
SUPPORT = os.getenv("SUPPORT_USERNAME", "@support")
GAMES = {
    "🎮 PUBG": "PUBG", "🎯 Standoff 2": "Standoff 2",
    "🟢 Null's Brawl": "Null's Brawl", "⭐ Brawl Stars": "Brawl Stars"
}
GAME_CODES = {
    "pubg": "PUBG", "standoff": "Standoff 2",
    "nulls": "Null's Brawl", "brawl": "Brawl Stars"
}
GAME_IMAGES = {
    "PUBG": "https://www.pubgmobile.com/images/event/brandassets/down-logo5.png",
    "Standoff 2": "https://png.klev.club/uploads/posts/2024-05/png-klev-club-h57e-p-nadpis-standoff-2-png-16.png",
    "Null's Brawl": "https://nulls.gg/assets/img/nb-icon.png",
    "Brawl Stars": "https://www.citypng.com/public/uploads/preview/hd-brawl-stars-logo-png-701751694787807fgd2stdjjh.png?v=2025091510"
}
PLANS = {"1 день": (1, 100), "7 дней": (7, 300), "30 дней": (30, 500), "Навсегда": (0, 2000)}
MENU = ReplyKeyboardMarkup(
    [["🎮 PUBG", "🎯 Standoff 2"], ["🟢 Null's Brawl", "⭐ Brawl Stars"],
     ["👤 Профиль", "💬 Поддержка"]], resize_keyboard=True
)

def connect():
    return psycopg.connect(DATABASE_URL, row_factory=dict_row)

def is_admin(user_id):
    return user_id in ADMIN_IDS

def admin_keyboard():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("📊 Статистика", callback_data="admin:stats"),
         InlineKeyboardButton("👥 Пользователи", callback_data="admin:users")],
        [InlineKeyboardButton("🔑 Последние ключи", callback_data="admin:keys"),
         InlineKeyboardButton("➕ Выдать ключ", callback_data="admin:issue")],
        [InlineKeyboardButton("⏳ Продлить", callback_data="admin:extend"),
         InlineKeyboardButton("🚫 Отозвать ключ", callback_data="admin:revoke")]
    ])

def init_db():
    with connect() as c:
        c.execute("""CREATE TABLE IF NOT EXISTS users(
            user_id BIGINT PRIMARY KEY, username TEXT NOT NULL DEFAULT '')""")
        c.execute("""CREATE TABLE IF NOT EXISTS purchases(
            id BIGSERIAL PRIMARY KEY, user_id BIGINT NOT NULL, game TEXT NOT NULL,
            plan TEXT NOT NULL, code TEXT UNIQUE NOT NULL, charge_id TEXT UNIQUE NOT NULL,
            expires_at TEXT, paid_at TEXT NOT NULL)""")
        c.execute("ALTER TABLE purchases ADD COLUMN IF NOT EXISTS revoked_at TEXT")

def new_key():
    alphabet = string.ascii_uppercase + string.digits
    return "FREW-" + "-".join("".join(secrets.choice(alphabet) for _ in range(4)) for _ in range(4))

def purchase_status(row):
    if row.get("revoked_at"):
        return "ОТОЗВАН"
    if row.get("expires_at"):
        try:
            if datetime.fromisoformat(row["expires_at"]) <= datetime.now(timezone.utc):
                return "ИСТЁК"
        except (ValueError, TypeError):
            pass
    return "АКТИВЕН"

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    u = update.effective_user
    with connect() as c:
        c.execute(
            "INSERT INTO users(user_id,username) VALUES(%s,%s) "
            "ON CONFLICT(user_id) DO UPDATE SET username=EXCLUDED.username",
            (u.id, u.username or "")
        )
    await update.message.reply_text(
        "Добро пожаловать!\nВыбери раздел. Здесь продаются цифровые подписки и ключи доступа.",
        reply_markup=MENU
    )

async def show_game(update, game):
    kb = [[InlineKeyboardButton(f"{name} — {price} ⭐", callback_data=f"buy|{game}|{name}")]
          for name, (_, price) in PLANS.items()]
    markup = InlineKeyboardMarkup(kb)
    caption = f"🎮 {game}\nВыбери срок подписки:"
    try:
        await update.message.reply_photo(
            photo=GAME_IMAGES[game], caption=caption, reply_markup=markup
        )
    except Exception:
        await update.message.reply_text(caption, reply_markup=markup)

async def profile(update):
    with connect() as c:
        rows = c.execute(
            "SELECT id,game,plan,code,expires_at,revoked_at FROM purchases "
            "WHERE user_id=%s ORDER BY id DESC", (update.effective_user.id,)
        ).fetchall()
    if not rows:
        await update.message.reply_text(
            f"👤 Профиль\nTelegram ID: {update.effective_user.id}\nПокупок пока нет.",
            reply_markup=MENU
        )
        return
    lines = [f"👤 Профиль\nTelegram ID: {update.effective_user.id}", "Покупки:"]
    for r in rows:
        until = r["expires_at"] or "без срока"
        lines.append(
            f"• #{r['id']} {r['game']} — {r['plan']}\n"
            f"  Статус: {purchase_status(r)}\n  Ключ: {r['code']}\n  До: {until}"
        )
    await update.message.reply_text("\n".join(lines), reply_markup=MENU)

async def text_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    t = update.message.text or ""
    if context.user_data.get("admin_action"):
        if not is_admin(update.effective_user.id):
            context.user_data.pop("admin_action", None)
            return
        await handle_admin_input(update, context, t)
        return
    if t in GAMES:
        await show_game(update, GAMES[t])
    elif t == "👤 Профиль":
        await profile(update)
    elif t == "💬 Поддержка":
        await update.message.reply_text(f"Поддержка: {SUPPORT}", reply_markup=MENU)
    else:
        await update.message.reply_text("Выбери раздел в меню.", reply_markup=MENU)

async def buy_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    try:
        _, game, plan = q.data.split("|", 2)
        _, price = PLANS[plan]
    except (ValueError, KeyError):
        await q.edit_message_text("Не удалось открыть покупку. Попробуй ещё раз.")
        return
    payload = f"sub:{q.from_user.id}:{game}:{plan}"
    await context.bot.send_invoice(
        q.message.chat_id, title=f"{game} — {plan}",
        description=f"Цифровая подписка: {game}, срок {plan}.",
        payload=payload, provider_token="", currency="XTR",
        prices=[LabeledPrice(plan, price)]
    )

async def precheckout(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.pre_checkout_query
    try:
        parts = q.invoice_payload.split(":")
        valid = (
            len(parts) == 4 and int(parts[1]) == q.from_user.id
            and parts[2] in GAMES.values() and parts[3] in PLANS
            and q.currency == "XTR" and q.total_amount == PLANS[parts[3]][1]
        )
    except Exception:
        valid = False
    await q.answer(ok=valid, error_message=None if valid else "Платёж не прошёл проверку. Напиши в поддержку.")

async def successful_payment(update: Update, context: ContextTypes.DEFAULT_TYPE):
    payment = update.message.successful_payment
    try:
        _, uid, game, plan = payment.invoice_payload.split(":", 3)
        uid = int(uid)
    except Exception:
        await update.message.reply_text("Платёж получен, но заказ требует проверки поддержки.")
        return
    if (uid != update.effective_user.id or game not in GAMES.values()
            or plan not in PLANS or payment.currency != "XTR"
            or payment.total_amount != PLANS[plan][1]):
        await update.message.reply_text("Платёж получен, но данные заказа не совпали. Напиши в поддержку.")
        return
    days, _ = PLANS[plan]
    now = datetime.now(timezone.utc)
    expiry = (now + timedelta(days=days)).isoformat() if days else None
    with connect() as c:
        exists = c.execute(
            "SELECT code FROM purchases WHERE charge_id=%s",
            (payment.telegram_payment_charge_id,)
        ).fetchone()
        if exists:
            return
        key = new_key()
        c.execute(
            "INSERT INTO purchases(user_id,game,plan,code,charge_id,expires_at,paid_at) "
            "VALUES(%s,%s,%s,%s,%s,%s,%s)",
            (uid, game, plan, key, payment.telegram_payment_charge_id, expiry, now.isoformat())
        )
    await update.message.reply_text(
        f"Оплата прошла!\nИгра: {game}\nСрок: {plan}\nТвой ключ: {key}\nОн также сохранён в профиле.",
        reply_markup=MENU
    )
    for admin_id in ADMIN_IDS:
        try:
            await context.bot.send_message(admin_id, f"Новая оплата: {uid} — {game}, {plan}, {payment.total_amount} ⭐")
        except Exception:
            pass

async def admin(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        await update.message.reply_text("Нет доступа.")
        return
    await update.message.reply_text("🛠 Панель администратора", reply_markup=admin_keyboard())

async def admin_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    if not is_admin(q.from_user.id):
        await q.answer("Нет доступа.", show_alert=True)
        return
    await q.answer()
    action = q.data.split(":", 1)[1]
    if action == "stats":
        with connect() as c:
            users = c.execute("SELECT COUNT(*) AS n FROM users").fetchone()["n"]
            total = c.execute("SELECT COUNT(*) AS n FROM purchases WHERE charge_id NOT LIKE 'manual-%'").fetchone()["n"]
            active = c.execute(
                "SELECT COUNT(*) AS n FROM purchases WHERE revoked_at IS NULL "
                "AND (expires_at IS NULL OR expires_at > %s)", (datetime.now(timezone.utc).isoformat(),)
            ).fetchone()["n"]
            stars = c.execute(
                "SELECT COALESCE(SUM(CASE plan WHEN '1 день' THEN 100 WHEN '7 дней' THEN 300 "
                "WHEN '30 дней' THEN 500 WHEN 'Навсегда' THEN 2000 ELSE 0 END),0) AS n "
                "FROM purchases WHERE charge_id NOT LIKE 'manual-%'"
            ).fetchone()["n"]
        msg = f"📊 Статистика\nПользователей: {users}\nОплаченных заказов: {total}\nАктивных ключей: {active}\nПолучено: {stars} ⭐"
    elif action == "users":
        with connect() as c:
            rows = c.execute("SELECT user_id,username FROM users ORDER BY user_id DESC LIMIT 20").fetchall()
        msg = "👥 Последние пользователи:\n" + ("\n".join(
            f"• {r['user_id']} @{r['username']}" if r["username"] else f"• {r['user_id']}" for r in rows
        ) or "Пользователей пока нет.")
    elif action == "keys":
        with connect() as c:
            rows = c.execute(
                "SELECT id,user_id,game,plan,code,expires_at,revoked_at FROM purchases ORDER BY id DESC LIMIT 15"
            ).fetchall()
        msg = "🔑 Последние ключи:\n" + ("\n".join(
            f"#{r['id']} | {r['user_id']} | {r['game']} | {purchase_status(r)}\n{r['code']}" for r in rows
        ) or "Ключей пока нет.")
    else:
        prompts = {
            "issue": ("issue", "➕ Отправь одной строкой: TELEGRAM_ID ИГРА СРОК\n"
                      "Пример: 123456 pubg 7\nИгры: pubg, standoff, nulls, brawl. Срок: 1, 7, 30, forever."),
            "extend": ("extend", "⏳ Отправь: ID_ПОКУПКИ ДНИ\nНапример: 12 7"),
            "revoke": ("revoke", "🚫 Отправь ID покупки, ключ которой нужно отозвать.")
        }
        state, msg = prompts[action]
        context.user_data["admin_action"] = state
    await q.message.reply_text(msg, reply_markup=admin_keyboard())

async def handle_admin_input(update: Update, context: ContextTypes.DEFAULT_TYPE, value: str):
    action = context.user_data.pop("admin_action", None)
    try:
        if action == "issue":
            parts = value.split()
            if len(parts) != 3:
                raise ValueError
            uid = int(parts[0])
            game = GAME_CODES[parts[1].lower()]
            plan = {"1": "1 день", "7": "7 дней", "30": "30 дней", "forever": "Навсегда"}[parts[2].lower()]
            days, _ = PLANS[plan]
            now = datetime.now(timezone.utc)
            expiry = (now + timedelta(days=days)).isoformat() if days else None
            key = new_key()
            with connect() as c:
                c.execute(
                    "INSERT INTO purchases(user_id,game,plan,code,charge_id,expires_at,paid_at) "
                    "VALUES(%s,%s,%s,%s,%s,%s,%s)",
                    (uid, game, plan, key, "manual-" + secrets.token_hex(16), expiry, now.isoformat())
                )
            try:
                await context.bot.send_message(uid, f"Администратор выдал ключ.\nИгра: {game}\nСрок: {plan}\nКлюч: {key}")
                result = "Ключ создан и отправлен пользователю."
            except Exception:
                result = f"Ключ создан, но пользователь не открыл бота. Передай ему вручную: {key}"
        elif action == "extend":
            parts = value.split()
            if len(parts) != 2:
                raise ValueError
            purchase_id, days = int(parts[0]), int(parts[1])
            if days < 1 or days > 3650:
                raise ValueError
            with connect() as c:
                row = c.execute(
                    "SELECT expires_at,revoked_at FROM purchases WHERE id=%s", (purchase_id,)
                ).fetchone()
                if not row:
                    result = "Покупка не найдена."
                elif row["revoked_at"]:
                    result = "Нельзя продлить отозванный ключ."
                elif not row["expires_at"]:
                    result = "У этой подписки нет срока действия."
                else:
                    old = datetime.fromisoformat(row["expires_at"])
                    base = max(old, datetime.now(timezone.utc))
                    new_expiry = (base + timedelta(days=days)).isoformat()
                    c.execute("UPDATE purchases SET expires_at=%s WHERE id=%s", (new_expiry, purchase_id))
                    result = f"Подписка #{purchase_id} продлена до {new_expiry}."
        elif action == "revoke":
            purchase_id = int(value.strip())
            with connect() as c:
                row = c.execute("SELECT id,revoked_at FROM purchases WHERE id=%s", (purchase_id,)).fetchone()
                if not row:
                    result = "Покупка не найдена."
                elif row["revoked_at"]:
                    result = "Этот ключ уже отозван."
                else:
                    c.execute(
                        "UPDATE purchases SET revoked_at=%s WHERE id=%s",
                        (datetime.now(timezone.utc).isoformat(), purchase_id)
                    )
                    result = f"Ключ покупки #{purchase_id} отозван."
        else:
            result = "Действие отменено."
    except (ValueError, KeyError):
        result = "Неверный формат. Открой нужный пункт панели и введи данные по примеру."
    await update.message.reply_text(result, reply_markup=admin_keyboard())

async def telegram_preflight():
    bot = Bot(TOKEN)
    try:
        await bot.initialize()
        me = await bot.get_me()
        info = await bot.get_webhook_info()
        logger.info(
            "Telegram API OK; bot=%s; webhook_set=%s; pending_updates=%s; last_error_date=%s; last_error=%s",
            me.username, bool(info.url), info.pending_update_count,
            info.last_error_date, info.last_error_message
        )
    finally:
        await bot.shutdown()

async def log_update(update: Update, context: ContextTypes.DEFAULT_TYPE):
    logger.info("Incoming Telegram update id=%s", update.update_id)

async def log_error(update: object, context: ContextTypes.DEFAULT_TYPE):
    logger.error("Unhandled Telegram update error", exc_info=context.error)

def restart_process():
    logger.warning("Scheduled 30-minute process restart")
    os.execv(sys.executable, [sys.executable, *sys.argv])


def main():
    logger.info("Starting FrewCheat bot")
    restart_timer = threading.Timer(30 * 60, restart_process)
    restart_timer.daemon = True
    restart_timer.start()
    asyncio.run(telegram_preflight())
    logger.info("Checking PostgreSQL connection and schema")
    init_db()
    logger.info("PostgreSQL OK; building Telegram application")
    app = Application.builder().token(TOKEN).build()
    app.add_error_handler(log_error)
    app.add_handler(TypeHandler(Update, log_update), group=-1)
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("admin", admin))
    app.add_handler(CallbackQueryHandler(admin_callback, pattern=r"^admin:"))
    app.add_handler(CallbackQueryHandler(buy_callback, pattern=r"^buy\|"))
    app.add_handler(PreCheckoutQueryHandler(precheckout))
    app.add_handler(MessageHandler(filters.SUCCESSFUL_PAYMENT, successful_payment))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, text_handler))
    host = os.environ["RENDER_EXTERNAL_HOSTNAME"]
    logger.info("Starting webhook listener at https://%s/telegram on port %s", host, os.environ.get("PORT", "10000"))
    app.run_webhook(
        listen="0.0.0.0", port=int(os.environ.get("PORT", "10000")),
        url_path="telegram", webhook_url=f"https://{host}/telegram",
        secret_token=secrets.token_urlsafe(32), allowed_updates=Update.ALL_TYPES
    )

if __name__ == "__main__":
    main()
