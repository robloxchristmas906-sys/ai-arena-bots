import os
import hashlib
import hmac
import logging
from contextlib import asynccontextmanager

import httpx
import uvicorn

from fastapi import FastAPI, Request, HTTPException
from telegram import Update, Bot
from telegram.ext import (
    Application,
    CommandHandler,
    ContextTypes,
)

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

OPENAI_KEY = os.environ["OPENAI_API_KEY"]
DEEPSEEK_KEY = os.environ["DEEPSEEK_API_KEY"]

GPT_TOKEN = os.environ["GPT_BOT_TOKEN"]
DEEPSEEK_TOKEN = os.environ["DEEPSEEK_BOT_TOKEN"]

BASE_URL = os.environ["RENDER_EXTERNAL_URL"].rstrip("/")
PORT = int(os.environ.get("PORT", 10000))

WEBHOOK_SECRET = hashlib.sha256(
    (GPT_TOKEN + "ai-arena-webhook").encode()
).hexdigest()[:32]

WEBHOOK_PATH = WEBHOOK_SECRET

gpt_app = Application.builder().token(GPT_TOKEN).build()
deepseek_bot = Bot(DEEPSEEK_TOKEN)


async def ask_ai(url, key, model, messages):
    async with httpx.AsyncClient(timeout=90) as client:
        response = await client.post(
            url,
            headers={"Authorization": f"Bearer {key}"},
            json={
                "model": model,
                "messages": messages,
            },
        )

        response.raise_for_status()

        return response.json()["choices"][0]["message"]["content"]


async def send_long_message(bot, chat_id, text):
    for i in range(0, len(text), 4000):
        await bot.send_message(
            chat_id=chat_id,
            text=text[i:i + 4000],
        )


async def ask(update: Update, context: ContextTypes.DEFAULT_TYPE):
    message = update.effective_message

    if not context.args:
        await message.reply_text(
            "Напиши вопрос после команды /ask."
        )
        return

    question = " ".join(context.args)
    chat_id = update.effective_chat.id

    await message.reply_text("Начинаем разговор! 🤖")

    try:
        # Первый ответ ChatGPT
        gpt_answer = await ask_ai(
            "https://api.openai.com/v1/chat/completions",
            OPENAI_KEY,
            "gpt-4o-mini",
            [
                {
                    "role": "system",
                    "content": (
                        "Ты ChatGPT в группе AI ARENA. "
                        "Отвечай дружелюбно и понятно."
                    ),
                },
                {
                    "role": "user",
                    "content": question,
                },
            ],
        )

        await send_long_message(
            gpt_app.bot,
            chat_id,
            "🤖 ChatGPT:\n\n" + gpt_answer,
        )

        # Ответ DeepSeek
        deepseek_answer = await ask_ai(
            "https://api.deepseek.com/chat/completions",
            DEEPSEEK_KEY,
            "deepseek-chat",
            [
                {
                    "role": "system",
                    "content": (
                        "Ты DeepSeek в группе AI ARENA. "
                        "Общайся с пользователем и ChatGPT."
                    ),
                },
                {
                    "role": "user",
                    "content": (
                        f"Вопрос пользователя: {question}\n\n"
                        f"Ответ ChatGPT: {gpt_answer}\n\n"
                        "Теперь ответь ChatGPT."
                    ),
                },
            ],
        )

        await send_long_message(
            deepseek_bot,
            chat_id,
            "🔵 DeepSeek:\n\n" + deepseek_answer,
        )

        # Финальный ответ ChatGPT
        final_answer = await ask_ai(
            "https://api.openai.com/v1/chat/completions",
            OPENAI_KEY,
            "gpt-4o-mini",
            [
                {
                    "role": "system",
                    "content": (
                        "Ты ChatGPT. Прочитай ответ DeepSeek "
                        "и продолжи разговор."
                    ),
                },
                {
                    "role": "user",
                    "content": (
                        f"Исходный вопрос: {question}\n\n"
                        f"Твой первый ответ: {gpt_answer}\n\n"
                        f"Ответ DeepSeek: {deepseek_answer}\n\n"
                        "Ответь ему."
                    ),
                },
            ],
        )

        await send_long_message(
            gpt_app.bot,
            chat_id,
            "🤖 ChatGPT:\n\n" + final_answer,
        )

    except Exception:
        logger.exception("Ошибка во время общения ботов")
        await message.reply_text(
            "Возникла ошибка. Проверь API-ключи и баланс API."
        )


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.effective_message.reply_text(
        "Привет! Это AI ARENA 🤖\n\n"
        "Напиши /ask и свой вопрос, "
        "чтобы начать разговор ChatGPT и DeepSeek."
    )


gpt_app.add_handler(CommandHandler("start", start))
gpt_app.add_handler(CommandHandler("ask", ask))


@asynccontextmanager
async def lifespan(app: FastAPI):
    await gpt_app.initialize()
    await gpt_app.start()
    await deepseek_bot.initialize()

    await gpt_app.bot.set_webhook(
        url=f"{BASE_URL}/webhook/{WEBHOOK_PATH}",
        secret_token=WEBHOOK_SECRET,
        allowed_updates=Update.ALL_TYPES,
        drop_pending_updates=True,
    )

    logger.info("AI ARENA запущена!")

    yield

    await gpt_app.bot.delete_webhook()
    await deepseek_bot.shutdown()
    await gpt_app.stop()
    await gpt_app.shutdown()


web_app = FastAPI(lifespan=lifespan)


@web_app.post("/webhook/{path_secret}")
async def telegram_webhook(
    path_secret: str,
    request: Request,
):
    if not hmac.compare_digest(path_secret, WEBHOOK_PATH):
        raise HTTPException(status_code=403)

    telegram_secret = request.headers.get(
        "X-Telegram-Bot-Api-Secret-Token", ""
    )

    if not hmac.compare_digest(telegram_secret, WEBHOOK_SECRET):
        raise HTTPException(status_code=403)

    data = await request.json()

    update = Update.de_json(data, gpt_app.bot)

    await gpt_app.process_update(update)

    return {"ok": True}


if __name__ == "__main__":
    uvicorn.run(
        web_app,
        host="0.0.0.0",
        port=PORT,
    )
