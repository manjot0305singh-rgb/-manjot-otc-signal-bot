
import os
import logging
import asyncio
import requests

from flask import Flask
from threading import Thread
from concurrent.futures import ThreadPoolExecutor

from telegram import Update
from telegram.ext import (
    Application,
    CommandHandler,
    ContextTypes
)

# SETTINGS
TELEGRAM_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
OTCFEED_KEY = os.getenv("OTCFEED_API_KEY")

BASE_URL = "https://otcfeed.com"
TIMEFRAME = "1m"
CANDLE_LIMIT = 300

logging.basicConfig(level=logging.INFO)

app = Flask(__name__)


@app.route("/")
def home():
    return "Manjot OTC Signal Bot is running!"


def api_get(endpoint, params=None):
    response = requests.get(
        BASE_URL + endpoint,
        params=params,
        headers={
            "Authorization": f"Bearer {OTCFEED_KEY}"
        },
        timeout=25
    )

    data = response.json()

    if response.status_code != 200 or not data.get("ok"):
        raise ValueError(
            data.get("error", f"API error {response.status_code}")
        )

    return data


def get_five_pairs():
    data = api_get("/v1/symbols")

    symbols = data.get("symbols", [])

    # Only Quotex OTC pairs
    pairs = [
        item for item in symbols
        if item.get("symbol", "").endswith("_otc")
        and item.get("broker", "quotex") == "quotex"
        and item.get("bars_1m", 0) >= 100
    ]

    # Select five with the most available historical candles
    pairs.sort(
        key=lambda x: x.get("bars_1m", 0),
        reverse=True
    )

    return pairs[:5]


def calculate_indicators(candles):
    candles = [
        c for c in candles
        if c.get("complete", True)
    ]

    closes = [float(c["close"]) for c in candles]

    if len(closes) < 20:
        raise ValueError("Not enough completed candles")

    # RSI 7 using Wilder smoothing
    changes = [
        closes[i] - closes[i - 1]
        for i in range(1, len(closes))
    ]

    gains = [max(x, 0) for x in changes]
    losses = [max(-x, 0) for x in changes]

    period = 7

    avg_gain = sum(gains[:period]) / period
    avg_loss = sum(losses[:period]) / period

    for i in range(period, len(gains)):
        avg_gain = (
            avg_gain * (period - 1) + gains[i]
        ) / period

        avg_loss = (
            avg_loss * (period - 1) + losses[i]
        ) / period

    if avg_loss == 0:
        rsi = 100 if avg_gain > 0 else 50
    else:
        rs = avg_gain / avg_loss
        rsi = 100 - (100 / (1 + rs))

    # SMMA 5
    smma = sum(closes[:5]) / 5

    for price in closes[5:]:
        smma = (smma * 4 + price) / 5

    return rsi, smma, closes[-1], len(closes)


def analyse_pair(pair):
    symbol = pair["symbol"]

    data = api_get(
        "/v1/candles",
        {
            "symbol": symbol,
            "tf": TIMEFRAME,
            "limit": CANDLE_LIMIT
        }
    )

    candles = data.get("candles", [])

    rsi, smma, price, count = calculate_indicators(candles)

    # Basic experimental conditions
    if rsi < 30 and price > smma:
        result = "CALL candidate"

    elif rsi > 70 and price < smma:
        result = "PUT candidate"

    else:
        result = "NO TRADE"

    return {
        "symbol": symbol,
        "rsi": rsi,
        "smma": smma,
        "price": price,
        "count": count,
        "result": result
    }


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "Welcome to Manjot OTC Signal Bot!\n\n"
        "/signal - Scan five OTC pairs\n"
        "/status - Check connection\n"
        "/help - Commands\n\n"
        "Research and demo testing only."
    )


async def status(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "Telegram: Running\n"
        "OTCFeed key: " +
        ("Configured" if OTCFEED_KEY else "Missing") +
        "\nMarket: Quotex OTC\n"
        "Data: Free plan, 15-minute delay"
    )


async def signal(update: Update, context: ContextTypes.DEFAULT_TYPE):
    message = await update.message.reply_text(
        "Scanning five Quotex OTC pairs...\nPlease wait."
    )

    try:
        pairs = await asyncio.to_thread(get_five_pairs)

        if not pairs:
            raise ValueError("No Quotex OTC pairs available")

        with ThreadPoolExecutor(max_workers=5) as executor:
            results = list(
                executor.map(analyse_pair, pairs)
            )

        # Display strongest indicator setups first
        results.sort(
            key=lambda x: (
                x["result"] != "CALL candidate"
                and x["result"] != "PUT candidate",
                min(abs(x["rsi"] - 30), abs(x["rsi"] - 70))
            )
        )

        output = "MANJOT OTC MARKET SCANNER\n"
        output += "━━━━━━━━━━━━━━━━━━\n\n"

        for i, item in enumerate(results, 1):
            output += (
                f"{i}. {item['symbol']}\n"
                f"Price: {item['price']}\n"
                f"RSI 7: {item['rsi']:.2f}\n"
                f"SMMA 5: {item['smma']:.5f}\n"
                f"Candles: {item['count']}\n"
                f"Result: {item['result']}\n\n"
            )

        output += (
            "━━━━━━━━━━━━━━━━━━\n"
            "Data delayed by 15 minutes.\n"
            "Experimental analysis only.\n"
            "Not live trading signals."
        )

        await message.edit_text(output)

    except Exception as e:
        logging.exception("Scanner error")
        await message.edit_text(
            "Scanner error:\n" + str(e)
        )


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "/start - Start bot\n"
        "/signal - Scan five pairs\n"
        "/status - Connection status\n"
        "/help - Help"
    )


def run_flask():
    app.run(
        host="0.0.0.0",
        port=int(os.environ.get("PORT", 10000))
    )


def main():
    if not TELEGRAM_TOKEN:
        raise ValueError("TELEGRAM_BOT_TOKEN missing")

    if not OTCFEED_KEY:
        raise ValueError("OTCFEED_API_KEY missing")

    Thread(target=run_flask, daemon=True).start()

    application = Application.builder().token(
        TELEGRAM_TOKEN
    ).build()

    application.add_handler(CommandHandler("start", start))
    application.add_handler(CommandHandler("status", status))
    application.add_handler(CommandHandler("signal", signal))
    application.add_handler(CommandHandler("help", help_command))

    logging.info("Manjot OTC bot starting...")

    application.run_polling()


if __name__ == "__main__":
    main()
