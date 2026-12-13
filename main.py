import os
import httpx
from telegram import Update, Bot
from telegram.ext import Application, CommandHandler, ContextTypes

OPENAI_KEY = os.environ["OPENAI_API_KEY"]
DEEPSEEK_KEY = os.environ["DEEPSEEK_API_KEY"]
GPT_TOKEN = os.environ["GPT_BOT_TOKEN"]
DEEPSEEK_TOKEN = os.environ["DEEPSEEK_BOT_TOKEN"]

deepseek_bot = Bot(DEEPSEEK_TOKEN)

async def ask_ai(url, key, model, messages):
    async with httpx.AsyncClient(timeout=90) as client:
        response = await client.post(
            url,
            headers={"Authorization": f"Bearer {key}"},
            json={
                "model": model,
                "messages": messages
            }
        )
        response.raise_for_status()
        return response.json()["choices"][0]["message"]["content"]

async def ask(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.args:
        await update.message.reply_text("Напиши: /ask и свой вопрос.")
        return

    question = " ".join(context.args)
    chat_id = update.effective_chat.id

    await update.message.reply_text("GPT думает...")

    try:
        gpt_answer = await ask_ai(
            "https://api.openai.com/v1/chat/completions",
            OPENAI_KEY,
            "gpt-4o-mini",
            [
                {"role": "system", "content": "Ты ChatGPT. Общайся дружелюбно с пользователем и DeepSeek."},
                {"role": "user", "content": question}
            ]
        )

        await context.bot.send_message(
            chat_id=chat_id,
            text="🤖 ChatGPT:\n\n" + gpt_answer[:4000]
        )

        deepseek_answer = await ask_ai(
            "https://api.deepseek.com/chat/completions",
            DEEPSEEK_KEY,
            "deepseek-chat",
            [
                {"role": "system", "content": "Ты DeepSeek. Ты общаешься с ChatGPT и пользователем. Отвечай естественно."},
                {"role": "user", "content": f"Пользователь сказал: {question}\n\nChatGPT ответил: {gpt_answer}\n\nОтветь ChatGPT."}
            ]
        )

        await deepseek_bot.send_message(
            chat_id=chat_id,
            text="🔵 DeepSeek:\n\n" + deepseek_answer[:4000]
        )

        final_answer = await ask_ai(
            "https://api.openai.com/v1/chat/completions",
            OPENAI_KEY,
            "gpt-4o-mini",
            [
                {"role": "system", "content": "Ты ChatGPT. Ответь на сообщение DeepSeek."},
                {"role": "user", "content": f"Вопрос: {question}\n\nТвой предыдущий ответ: {gpt_answer}\n\nОтвет DeepSeek: {deepseek_answer}\n\nПродолжи разговор."}
            ]
        )

        await context.bot.send_message(
            chat_id=chat_id,
            text="🤖 ChatGPT:\n\n" + final_answer[:4000]
        )

    except Exception as error:
        print("Ошибка:", error)
        await update.message.reply_text(
            "Произошла ошибка. Проверь API-ключи и настройки."
        )

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "Привет! Я ChatGPT.\n"
        "Напиши /ask и вопрос, чтобы начать разговор с DeepSeek."
    )

def main():
    app = Application.builder().token(GPT_TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("ask", ask))
    print("AI ARENA запущена!")
    app.run_polling()

if __name__ == "__main__":
    main()
