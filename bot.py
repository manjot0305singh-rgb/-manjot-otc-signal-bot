import os
import json
import logging
import asyncio
import requests

from datetime import datetime
from zoneinfo import ZoneInfo
from flask import Flask
from threading import Thread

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

# Five predefined currency pairs
PAIRS = [
    "EURUSD_otc",
    "USDEGP_otc",
    "AUDCHF_otc",
    "AUDCAD_otc",
    "EURJPY_otc"
]

CACHE_FILE = "daily_scan.json"

logging.basicConfig(level=logging.INFO)
app = Flask(__name__)


@app.route("/")
def home():
    return "Manjot OTC Signal Bot is running!"


def today():
    return datetime.now(
        ZoneInfo("Asia/Kolkata")
    ).strftime("%Y-%m-%d")


def load_cache():
    if os.path.exists(CACHE_FILE):
        try:
            with open(CACHE_FILE, "r") as f:
                return json.load(f)
        except Exception:
            pass

    return {}


def save_cache(data):
    with open(CACHE_FILE, "w") as f:
        json.dump(data, f)


def api_get(endpoint, params=None):
    response = requests.get(
        BASE_URL + endpoint,
        params=params,
        headers={
            "Authorization": f"Bearer {OTCFEED_KEY}"
        },
        timeout=25
    )

    try:
        data = response.json()
    except Exception:
        raise ValueError("Invalid API response")

    if response.status_code != 200 or not data.get("ok"):
        raise ValueError(
            data.get("error", f"API error {response.status_code}")
        )

    return data


def calculate_indicators(candles):
    candles = [
        c for c in candles
        if c.get("complete", True)
    ]

    closes = [float(c["close"]) for c in candles]

    if len(closes) < 20:
        raise ValueError("Not enough completed candles")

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
            avg_gain * 6 + gains[i]
        ) / 7

        avg_loss = (
            avg_loss * 6 + losses[i]
        ) / 7

    if avg_loss == 0:
        rsi = 100 if avg_gain > 0 else 50
    else:
        rs = avg_gain / avg_loss
        rsi = 100 - (100 / (1 + rs))

    smma = sum(closes[:5]) / 5

    for price in closes[5:]:
        smma = (smma * 4 + price) / 5

    return rsi, smma, closes[-1], len(closes)


def analyse_pair(symbol):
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

    if rsi < 30 and price > smma:
        result = "CALL candidate"

    elif rsi > 70 and price < smma:
        result = "PUT candidate"

    else:
        result = "NO TRADE"

    return {
        "symbol": symbol,
        "rsi": round(rsi, 2),
        "smma": smma,
        "price": price,
        "count": count,
        "result": result
    }


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "Welcome to Manjot OTC Signal Bot!\n\n"
        "/signal - Daily five-pair scan\n"
        "/status - Check bot status\n"
        "/help - Commands\n\n"
        "Demo research only."
    )


async def status(update: Update, context: ContextTypes.DEFAULT_TYPE):
    cache = load_cache()
    scanned = cache.get(today(), {})

    await update.message.reply_text(
        "MANJOT OTC BOT STATUS\n\n"
        "Telegram: Running\n"
        "OTCFeed: " +
        ("Configured" if OTCFEED_KEY else "Missing") +
        "\nPairs: 5\n"
        f"Today's pairs attempted: {len(scanned)}/5\n"
        "Data delay: 15 minutes"
    )


async def signal(update: Update, context: ContextTypes.DEFAULT_TYPE):
    cache = load_cache()
    date = today()

    if date not in cache:
        cache[date] = {}

    daily = cache[date]

    if len(daily) >= len(PAIRS):
        output = "TODAY'S SCAN ALREADY COMPLETED\n\n"

        for symbol, result in daily.items():
            output += f"{symbol}: {result.get('result', 'ERROR')}\n"

        output += "\nTry again tomorrow."
        await update.message.reply_text(output)
        return

    message = await update.message.reply_text(
        "Starting today's five-pair scan...\n"
        "Each pair will be requested only once."
    )

    for symbol in PAIRS:
        if symbol in daily:
            continue

        try:
            result = await asyncio.to_thread(
                analyse_pair, symbol
            )

            daily[symbol] = {
                "result": result["result"],
                "details": result
            }

        except Exception as e:
            logging.exception("Error scanning %s", symbol)

            daily[symbol] = {
                "result": "ERROR",
                "error": str(e)
            }

        # Save after every attempt
        save_cache(cache)

    output = "MANJOT OTC MARKET SCANNER\n"
    output += "━━━━━━━━━━━━━━━━━━\n\n"

    for symbol in PAIRS:
        item = daily.get(symbol, {})

        if item.get("result") == "ERROR":
            output += (
                f"{symbol}\n"
                f"Error: {item.get('error', 'Unknown error')}\n\n"
            )
            continue

        details = item.get("details", {})

        output += (
            f"{symbol}\n"
            f"Price: {details.get('price')}\n"
            f"RSI 7: {details.get('rsi')}\n"
            f"SMMA 5: {details.get('smma', 0):.5f}\n"
            f"Result: {details.get('result')}\n\n"
        )

    output += (
        "━━━━━━━━━━━━━━━━━━\n"
        "Daily scan completed.\n"
        "Data delayed by 15 minutes.\n"
        "Experimental analysis only.\n"
        "Not live trading signals."
    )

    await message.edit_text(output)


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "/start - Start bot\n"
        "/signal - Daily scan\n"
        "/status - Check status\n"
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
