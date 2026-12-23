import os, secrets, string
from datetime import datetime, timedelta, timezone

import psycopg
from psycopg.rows import dict_row
from telegram import Update, ReplyKeyboardMarkup, InlineKeyboardMarkup, InlineKeyboardButton, LabeledPrice
from telegram.ext import Application, CommandHandler, CallbackQueryHandler, MessageHandler, PreCheckoutQueryHandler, ContextTypes, filters

TOKEN = os.environ["BOT_TOKEN"]
DATABASE_URL = os.environ["DATABASE_URL"]
ADMIN_IDS = {int(x) for x in os.getenv("ADMIN_IDS", "").split(",") if x.strip()}
SUPPORT = os.getenv("SUPPORT_USERNAME", "@support")
GAMES = {"🎮 PUBG":"PUBG", "🎯 Standoff 2":"Standoff 2", "🟢 Null's Brawl":"Null's Brawl", "⭐ Brawl Stars":"Brawl Stars"}
PLANS = {"1 день":(1,25), "7 дней":(7,100), "30 дней":(30,250), "Навсегда":(0,700)}
MENU = ReplyKeyboardMarkup([["🎮 PUBG","🎯 Standoff 2"],["🟢 Null's Brawl","⭐ Brawl Stars"],["👤 Профиль","💬 Поддержка"]], resize_keyboard=True)

def connect():
    return psycopg.connect(DATABASE_URL, row_factory=dict_row)

def init_db():
    with connect() as c:
        c.execute("""CREATE TABLE IF NOT EXISTS users(
            user_id BIGINT PRIMARY KEY, username TEXT NOT NULL DEFAULT '')""")
        c.execute("""CREATE TABLE IF NOT EXISTS purchases(
            id BIGSERIAL PRIMARY KEY, user_id BIGINT NOT NULL, game TEXT NOT NULL,
            plan TEXT NOT NULL, code TEXT UNIQUE NOT NULL, charge_id TEXT UNIQUE NOT NULL,
            expires_at TEXT, paid_at TEXT NOT NULL)""")

def new_key():
    alphabet=string.ascii_uppercase+string.digits
    return "FREW-"+"-".join("".join(secrets.choice(alphabet) for _ in range(4)) for _ in range(4))

async def start(update:Update, context:ContextTypes.DEFAULT_TYPE):
    u=update.effective_user
    with connect() as c:
        c.execute("INSERT INTO users(user_id,username) VALUES(%s,%s) ON CONFLICT(user_id) DO UPDATE SET username=EXCLUDED.username",(u.id,u.username or ""))
    await update.message.reply_text("Добро пожаловать!\nВыбери раздел. Здесь продаются цифровые подписки и ключи доступа.",reply_markup=MENU)

async def show_game(update, game):
    kb=[[InlineKeyboardButton(f"{n} — {p} ⭐",callback_data=f"buy|{game}|{n}")] for n,(_,p) in PLANS.items()]
    await update.message.reply_text(f"{game}\nВыбери срок:",reply_markup=InlineKeyboardMarkup(kb))

async def profile(update):
    with connect() as c:
        rows=c.execute("SELECT game,plan,code,expires_at FROM purchases WHERE user_id=%s ORDER BY id DESC",(update.effective_user.id,)).fetchall()
    if not rows:
        await update.message.reply_text(f"👤 Профиль\nTelegram ID: {update.effective_user.id}\nПокупок пока нет.",reply_markup=MENU); return
    lines=[f"👤 Профиль\nTelegram ID: {update.effective_user.id}","Покупки:"]
    for r in rows: lines.append(f"• {r['game']} — {r['plan']}\n  Ключ: {r['code']}\n  До: {r['expires_at'] or 'без срока'}")
    await update.message.reply_text("\n".join(lines),reply_markup=MENU)

async def text_handler(update:Update, context:ContextTypes.DEFAULT_TYPE):
    t=update.message.text
    if t in GAMES: await show_game(update,GAMES[t])
    elif t=="👤 Профиль": await profile(update)
    elif t=="💬 Поддержка": await update.message.reply_text(f"Поддержка: {SUPPORT}",reply_markup=MENU)
    else: await update.message.reply_text("Выбери раздел в меню.",reply_markup=MENU)

async def buy_callback(update:Update, context:ContextTypes.DEFAULT_TYPE):
    q=update.callback_query; await q.answer()
    try: _,game,plan=q.data.split("|",2); days,price=PLANS[plan]
    except (ValueError,KeyError): await q.edit_message_text("Не удалось открыть покупку. Попробуй ещё раз."); return
    payload=f"sub:{q.from_user.id}:{game}:{plan}"
    await context.bot.send_invoice(q.message.chat_id,title=f"{game} — {plan}",description=f"Цифровая подписка: {game}, срок {plan}.",payload=payload,provider_token="",currency="XTR",prices=[LabeledPrice(plan,price)])

async def precheckout(update:Update, context:ContextTypes.DEFAULT_TYPE):
    q=update.pre_checkout_query
    try:
        parts=q.invoice_payload.split(":")
        valid=(len(parts)==4 and int(parts[1])==q.from_user.id and parts[2] in GAMES.values() and parts[3] in PLANS and q.currency=="XTR" and q.total_amount==PLANS[parts[3]][1])
    except Exception: valid=False
    await q.answer(ok=valid,error_message=None if valid else "Платёж не прошёл проверку. Напиши в поддержку.")

async def successful_payment(update:Update, context:ContextTypes.DEFAULT_TYPE):
    payment=update.message.successful_payment
    try: _,uid,game,plan=payment.invoice_payload.split(":",3); uid=int(uid)
    except Exception:
        await update.message.reply_text("Платёж получен, но заказ требует проверки поддержки."); return
    if uid != update.effective_user.id or game not in GAMES.values() or plan not in PLANS or payment.currency!="XTR" or payment.total_amount!=PLANS[plan][1]:
        await update.message.reply_text("Платёж получен, но данные заказа не совпали. Напиши в поддержку."); return
    days,_=PLANS[plan]; now=datetime.now(timezone.utc)
    expiry=(now+timedelta(days=days)).isoformat() if days else None
    with connect() as c:
        exists=c.execute("SELECT code FROM purchases WHERE charge_id=%s",(payment.telegram_payment_charge_id,)).fetchone()
        if exists: return
        key=new_key()
        c.execute("INSERT INTO purchases(user_id,game,plan,code,charge_id,expires_at,paid_at) VALUES(%s,%s,%s,%s,%s,%s,%s)",(uid,game,plan,key,payment.telegram_payment_charge_id,expiry,now.isoformat()))
    await update.message.reply_text(f"Оплата прошла!\nИгра: {game}\nСрок: {plan}\nТвой ключ: {key}\nОн также сохранён в профиле.",reply_markup=MENU)
    for admin_id in ADMIN_IDS:
        try: await context.bot.send_message(admin_id,f"Новая оплата: {uid} — {game}, {plan}, {payment.total_amount} ⭐")
        except Exception: pass

async def admin(update:Update, context:ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id not in ADMIN_IDS:
        await update.message.reply_text("Нет доступа."); return
    with connect() as c:
        users=c.execute("SELECT COUNT(*) AS n FROM users").fetchone()["n"]
        sales=c.execute("SELECT COUNT(*) AS n FROM purchases").fetchone()["n"]
    await update.message.reply_text(f"🛠 Админ-панель\nПользователей: {users}\nПокупок: {sales}\nКоманды: /users, /keys, /issue")

async def users_cmd(update:Update, context:ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id not in ADMIN_IDS: return
    with connect() as c: n=c.execute("SELECT COUNT(*) AS n FROM users").fetchone()["n"]
    await update.message.reply_text(f"Всего пользователей: {n}")

async def keys_cmd(update:Update, context:ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id not in ADMIN_IDS: return
    with connect() as c: rows=c.execute("SELECT user_id,game,plan,code FROM purchases ORDER BY id DESC LIMIT 20").fetchall()
    await update.message.reply_text("\n".join(f"{r['user_id']} | {r['game']} | {r['plan']} | {r['code']}" for r in rows) or "Покупок пока нет.")

async def issue_cmd(update:Update, context:ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id not in ADMIN_IDS: return
    if len(context.args) != 3:
        await update.message.reply_text("Формат: /issue TELEGRAM_ID ИГРА СРОК\nПример: /issue 123456 PUBG 7"); return
    try:
        uid=int(context.args[0]); game= {"pubg":"PUBG","standoff":"Standoff 2","nulls":"Null's Brawl","brawl":"Brawl Stars"}[context.args[1].lower()]
        plan={"1":"1 день","7":"7 дней","30":"30 дней","forever":"Навсегда"}[context.args[2].lower()]
    except (ValueError,KeyError):
        await update.message.reply_text("Игра: pubg, standoff, nulls, brawl. Срок: 1, 7, 30 или forever."); return
    days,_=PLANS[plan]; now=datetime.now(timezone.utc); expiry=(now+timedelta(days=days)).isoformat() if days else None
    key=new_key()
    with connect() as c:
        c.execute("INSERT INTO purchases(user_id,game,plan,code,charge_id,expires_at,paid_at) VALUES(%s,%s,%s,%s,%s,%s,%s)",(uid,game,plan,key,"manual-"+secrets.token_hex(16),expiry,now.isoformat()))
    try:
        await context.bot.send_message(uid,f"Администратор выдал ключ.\nИгра: {game}\nСрок: {plan}\nКлюч: {key}")
        await update.message.reply_text("Ключ создан и отправлен пользователю.")
    except Exception:
        await update.message.reply_text(f"Ключ создан, но пользователь не открыл бота. Передай ему вручную: {key}")

def main():
    init_db()
    app=Application.builder().token(TOKEN).build()
    app.add_handler(CommandHandler("start",start))
    app.add_handler(CommandHandler("admin",admin))
    app.add_handler(CommandHandler("users",users_cmd))
    app.add_handler(CommandHandler("keys",keys_cmd))
    app.add_handler(CommandHandler("issue",issue_cmd))
    app.add_handler(CallbackQueryHandler(buy_callback,pattern=r"^buy\|"))
    app.add_handler(PreCheckoutQueryHandler(precheckout))
    app.add_handler(MessageHandler(filters.SUCCESSFUL_PAYMENT,successful_payment))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND,text_handler))
    host=os.environ["RENDER_EXTERNAL_HOSTNAME"]
    app.run_webhook(listen="0.0.0.0",port=int(os.environ.get("PORT","10000")),url_path="telegram",webhook_url=f"https://{host}/telegram",secret_token=secrets.token_urlsafe(32),allowed_updates=Update.ALL_TYPES)

if __name__=="__main__": main()
