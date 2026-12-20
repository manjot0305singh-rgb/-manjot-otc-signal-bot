
import os
import threading
from flask import Flask
from telegram import Update
from telegram.ext import (
    Application,
    CommandHandler,
    ContextTypes
)

TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")

app = Flask(__name__)

@app.route("/")
def home():
    return "Manjot OTC Signal Bot is running!"

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "Welcome to Manjot OTC Signal Bot!\n\n"
        "Bot status: Online\n"
        "Strategy: RSI 7 + SMMA 5\n"
        "Timeframe: 1 minute\n"
        "Expiry: 1 minute\n\n"
        "Live OTC data: Not connected yet.\n"
        "No live trading signals are available yet.\n\n"
        "Commands:\n"
        "/status - Check bot status\n"
        "/help - Show help"
    )

async def status(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "Bot: Online\n"
        "Telegram: Connected\n"
        "Market data: Not connected\n"
        "Signals: Disabled until data is verified"
    )

async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "Manjot OTC Signal Bot\n"
        "Use /start or /status to check the bot."
    )

def run_server():
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 10000)))

def main():
    if not TOKEN:
        raise RuntimeError("TELEGRAM_BOT_TOKEN is missing")

    threading.Thread(target=run_server, daemon=True).start()

    application = Application.builder().token(TOKEN).build()

    application.add_handler(CommandHandler("start", start))
    application.add_handler(CommandHandler("status", status))
    application.add_handler(CommandHandler("help", help_command))

    application.run_polling()

if __name__ == "__main__":
    main()
