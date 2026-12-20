import os
import logging
import requests
from flask import Flask
from threading import Thread
from telegram import Update
from telegram.ext import (
    Application,
    CommandHandler,
    ContextTypes
)

TELEGRAM_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
OTCFEED_KEY = os.getenv("OTCFEED_API_KEY")

PAIR = "EURUSD_otc"
TIMEFRAME = "1m"

logging.basicConfig(level=logging.INFO)

app = Flask(__name__)

@app.route("/")
def home():
    return "Manjot OTC Signal Bot is running!"

def get_market_data():
    if not OTCFEED_KEY:
        raise ValueError("OTCFEED_API_KEY is missing")

    response = requests.get(
        "https://otcfeed.com/v1/candles",
        params={
            "symbol": PAIR,
            "tf": TIMEFRAME,
            "limit": 300
        },
        headers={
            "Authorization": f"Bearer {OTCFEED_KEY}"
        },
        timeout=20
    )

    data = response.json()

    if response.status_code != 200 or not data.get("ok"):
        raise ValueError(data.get("error", "OTCFeed API error"))

    candles = data.get("candles", [])

    if not candles:
        raise ValueError("No candles received")

    return candles

def calculate_indicators(bars):
    bars = [b for b in bars if b.get("complete", True)]

    closes = [float(bar["close"]) for bar in bars]

    if len(closes) < 20:
        raise ValueError("Not enough completed candles")

    # RSI 7
    changes = [
        closes[i] - closes[i - 1]
        for i in range(1, len(closes))
    ]

    gains = [max(x, 0) for x in changes]
    losses = [max(-x, 0) for x in changes]

    period = 7
    avg_gain = sum(gains[-period:]) / period
    avg_loss = sum(losses[-period:]) / period

    if avg_loss == 0:
        rsi = 100 if avg_gain > 0 else 50
    else:
        rs = avg_gain / avg_loss
        rsi = 100 - (100 / (1 + rs))

    # SMMA 5
    smma = closes[0]

    for price in closes[1:]:
        smma = (smma * 4 + price) / 5

    return rsi, smma, closes[-1], len(closes)

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "Welcome to Manjot OTC Signal Bot!\n\n"
        "/signal - Market analysis\n"
        "/status - Connection status\n"
        "/help - Commands\n\n"
        "For research and demo testing only."
    )

async def status(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "Telegram bot: Running\n"
        "OTCFeed key: " +
        ("Configured" if OTCFEED_KEY else "Missing") +
        "\nMarket: Quotex OTC\n"
        "Pair: " + PAIR +
        "\nData: Free API may be delayed 15 minutes."
    )

async def signal(update: Update, context: ContextTypes.DEFAULT_TYPE):
    message = await update.message.reply_text(
        "Fetching OTCFeed candles..."
    )

    try:
        import asyncio

        bars = await asyncio.to_thread(get_market_data)

        rsi, smma, price, count = calculate_indicators(bars)

        if rsi < 30 and price > smma:
            result = "CALL candidate"
        elif rsi > 70 and price < smma:
            result = "PUT candidate"
        else:
            result = "NO TRADE"

        payout = "Unavailable"

        text = (
            "QUOTEX OTC ANALYSIS\n\n"
            f"Pair: {PAIR}\n"
            "Timeframe: 1 minute\n"
            f"Completed candles: {count}\n"
            f"Latest price: {price}\n"
            f"RSI 7: {rsi:.2f}\n"
            f"SMMA 5: {smma:.5f}\n\n"
            f"Result: {result}\n\n"
            "WARNING: Free API data is delayed by 15 minutes.\n"
            "This is not a live trading signal."
        )

        await message.edit_text(text)

    except Exception as e:
        logging.exception("OTCFeed error")
        await message.edit_text(
            "OTCFeed error:\n" + str(e)
        )

async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "/start - Start bot\n"
        "/signal - Analyze candles\n"
        "/status - Check connection\n"
        "/help - Help"
    )

def run_flask():
    app.run(
        host="0.0.0.0",
        port=int(os.environ.get("PORT", 10000))
    )

def main():
    if not TELEGRAM_TOKEN:
        raise ValueError("TELEGRAM_BOT_TOKEN is missing")

    if not OTCFEED_KEY:
        raise ValueError("OTCFEED_API_KEY is missing")

    Thread(target=run_flask, daemon=True).start()

    application = Application.builder().token(TELEGRAM_TOKEN).build()

    application.add_handler(CommandHandler("start", start))
    application.add_handler(CommandHandler("status", status))
    application.add_handler(CommandHandler("signal", signal))
    application.add_handler(CommandHandler("help", help_command))

    logging.info("Manjot OTC bot starting...")
    application.run_polling()

if __name__ == "__main__":
    main()
