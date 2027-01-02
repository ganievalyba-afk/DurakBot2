import asyncio
import json
import logging
import os
from pathlib import Path

from aiogram import Bot, Dispatcher
from aiogram.filters import Command
from aiogram.types import Message
from dotenv import load_dotenv

load_dotenv()
logging.basicConfig(level=logging.INFO)
log = logging.getLogger("funpay-ai-manager")

TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
OWNER_ID_RAW = os.getenv("TELEGRAM_OWNER_ID", "").strip()
DATA_FILE = Path("data/settings.json")

if not TOKEN:
    raise RuntimeError("Set TELEGRAM_BOT_TOKEN in your environment.")
if not OWNER_ID_RAW.isdigit():
    raise RuntimeError("Set TELEGRAM_OWNER_ID to your numeric Telegram user ID.")

OWNER_ID = int(OWNER_ID_RAW)
dp = Dispatcher()


def load_settings() -> dict:
    DATA_FILE.parent.mkdir(parents=True, exist_ok=True)
    if DATA_FILE.exists():
        try:
            return json.loads(DATA_FILE.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            log.exception("Could not read settings; using defaults.")
    return {"autoreplies_enabled": False}


def save_settings(settings: dict) -> None:
    DATA_FILE.parent.mkdir(parents=True, exist_ok=True)
    DATA_FILE.write_text(
        json.dumps(settings, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def is_owner(message: Message) -> bool:
    return bool(message.from_user and message.from_user.id == OWNER_ID)


async def deny_non_owner(message: Message) -> bool:
    if is_owner(message):
        return False
    await message.answer("Этот бот доступен только владельцу.")
    return True


@dp.message(Command("start"))
async def start(message: Message) -> None:
    if await deny_non_owner(message):
        return
    await message.answer(
        "🤖 FunPay AI Manager запущен.\n\n"
        "Команды:\n"
        "/status — состояние настроек\n"
        "/autoreply_on — включить шаблонные автоответы\n"
        "/autoreply_off — выключить автоответы\n"
        "/help — помощь\n\n"
        "Пока подключена только Telegram-панель. "
        "События FunPay появятся после настройки адаптера."
    )


@dp.message(Command("help"))
async def help_command(message: Message) -> None:
    if await deny_non_owner(message):
        return
    await message.answer(
        "Панель управления FunPay.\n"
        "/status — проверить настройки\n"
        "/autoreply_on и /autoreply_off — переключить автоответы.\n"
        "Не отправляйте сюда пароли FunPay, коды подтверждения или платёжные данные."
    )


@dp.message(Command("status"))
async def status(message: Message) -> None:
    if await deny_non_owner(message):
        return
    settings = load_settings()
    enabled = settings.get("autoreplies_enabled", False)
    await message.answer(
        "Состояние: работает 🟢\n"
        f"Автоответы: {'включены' if enabled else 'выключены'}\n"
        "FunPay: ещё не подключён"
    )


@dp.message(Command("autoreply_on"))
async def autoreply_on(message: Message) -> None:
    if await deny_non_owner(message):
        return
    settings = load_settings()
    settings["autoreplies_enabled"] = True
    save_settings(settings)
    await message.answer("Шаблонные автоответы включены в настройках. Сам обработчик FunPay ещё не подключён.")


@dp.message(Command("autoreply_off"))
async def autoreply_off(message: Message) -> None:
    if await deny_non_owner(message):
        return
    settings = load_settings()
    settings["autoreplies_enabled"] = False
    save_settings(settings)
    await message.answer("Автоответы выключены.")


async def main() -> None:
    bot = Bot(token=TOKEN)
    try:
        await dp.start_polling(bot)
    finally:
        await bot.session.close()


if __name__ == "__main__":
    asyncio.run(main())
