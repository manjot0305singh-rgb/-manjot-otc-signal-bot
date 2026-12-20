import os
import logging
from flask import Flask
from threading import Thread
from telegram import Update
from telegram.ext import (
    Application,
    CommandHandler,
    ContextTypes
)
from otcharts import Client

# SETTINGS
TELEGRAM_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
OTCHARTS_KEY = os.getenv("OTCHARTS_API_KEY")

PAIR = "EURUSD_otc"
TIMEFRAME = 60

logging.basicConfig(level=logging.INFO)

app = Flask(__name__)

@app.route("/")
def home():
    return "OTC Telegram Bot is running!"

def get_market_data():
    if not OTCHARTS_KEY:
        raise ValueError("OTCHARTS_API_KEY is missing")

    otc = Client()

    bars = otc.candles(
        "quotex",
        PAIR,
        tf=TIMEFRAME,
        limit=300
    )

    return bars

def calculate_indicators(bars):
    closes = [float(bar.close) for bar in bars]

    if len(closes) < 20:
        raise ValueError("Not enough candle data")

    # RSI 7
    period = 7
    gains = []
    losses = []

    for i in range(1, len(closes)):
        change = closes[i] - closes[i - 1]
        gains.append(max(change, 0))
        losses.append(max(-change, 0))

    avg_gain = sum(gains[-period:]) / period
    avg_loss = sum(losses[-period:]) / period

    if avg_loss == 0:
        rsi = 100
    else:
        rs = avg_gain / avg_loss
        rsi = 100 - (100 / (1 + rs))

    # SMMA 5
    smma = closes[0]

    for price in closes[1:]:
        smma = (smma * 4 + price) / 5

    return rsi, smma, closes[-1]

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "Welcome to Manjot OTC Signal Bot!\n\n"
        "Commands:\n"
        "/signal - Check market analysis\n"
        "/status - Check connection\n"
        "/help - Show commands\n\n"
        "Signals are for analysis and demo testing only."
    )

async def status(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "Telegram bot: Running\n"
        "OTCharts connection: Configured if API key is valid\n"
        "Market: Quotex OTC\n"
        "Pair: " + PAIR
    )

async def signal(update: Update, context: ContextTypes.DEFAULT_TYPE):
    message = await update.message.reply_text(
        "Fetching market candles. Please wait..."
    )

    try:
        bars = await __import__("asyncio").to_thread(get_market_data)

        rsi, smma, price = calculate_indicators(bars)

        # Basic conservative test conditions
        if rsi < 30 and price > smma:
            result = "CALL candidate"
        elif rsi > 70 and price < smma:
            result = "PUT candidate"
        else:
            result = "NO TRADE"

        text = (
            "QUOTEX OTC ANALYSIS\n\n"
            f"Pair: {PAIR}\n"
            f"Timeframe: 1 minute\n"
            f"Candles received: {len(bars)}\n"
            f"Latest price: {price}\n"
            f"RSI 7: {rsi:.2f}\n"
            f"SMMA 5: {smma:.5f}\n\n"
            f"Result: {result}\n\n"
            "This is an experimental indicator check, "
            "not a verified trading signal."
        )

        await message.edit_text(text)

    except Exception as e:
        logging.exception("Market data error")
        await message.edit_text(
            "Market data error:\n" + str(e)
        )

async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "/start - Start bot\n"
        "/signal - Analyze candles\n"
        "/status - Check bot status\n"
        "/help - Help"
    )

def run_flask():
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 10000)))

def main():
    if not TELEGRAM_TOKEN:
        raise ValueError("TELEGRAM_BOT_TOKEN is missing")

    if not OTCHARTS_KEY:
        raise ValueError("OTCHARTS_API_KEY is missing")

    Thread(target=run_flask, daemon=True).start()

    application = Application.builder().token(TELEGRAM_TOKEN).build()

    application.add_handler(CommandHandler("start", start))
    application.add_handler(CommandHandler("status", status))
    application.add_handler(CommandHandler("signal", signal))
    application.add_handler(CommandHandler("help", help_command))

    logging.info("Telegram bot starting...")
    application.run_polling()

if __name__ == "__main__":
    main()
