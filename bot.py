"""
Single-file Telegram OTC signal bot (SMMA 5 + RSI 7).
Paste this whole file as your bot file (e.g. main.py / bot.py).
Set TELEGRAM_BOT_TOKEN in Render Environment. Do not paste your token in code.
Signal/paper-trading only: no Quotex connection, no auto-trading.
"""
"""
1-minute OTC signal engine based on the chart Manjot shared:
  - Pair example: USD/EGP (OTC)
  - Moving Average: SMMA 5
  - RSI: period 7, levels 70 / 30

This is a SIGNAL / paper-trading tool only.
It does not connect to Quotex, does not place trades, and cannot
guarantee wins. Quotex has no official public API for this.

Input: CSV with columns timestamp,open,high,low,close
Output: UP / DOWN / WAIT with reasons, for the NEXT 1-minute candle.
"""
import csv
import sys
from dataclasses import dataclass


@dataclass
class Candle:
    timestamp: str
    open: float
    high: float
    low: float
    close: float


def smma(values, period=5):
    """Smoothed moving average, seeded with SMA of first `period` values."""
    if len(values) < period:
        return [None] * len(values)
    out = [None] * (period - 1)
    current = sum(values[:period]) / period
    out.append(current)
    for v in values[period:]:
        current = (current * (period - 1) + v) / period
        out.append(current)
    return out


def rsi(values, period=7):
    """Wilder RSI."""
    if len(values) <= period:
        return [None] * len(values)
    gains, losses = [], []
    for i in range(1, period + 1):
        diff = values[i] - values[i - 1]
        gains.append(max(diff, 0.0))
        losses.append(max(-diff, 0.0))
    avg_gain = sum(gains) / period
    avg_loss = sum(losses) / period
    out = [None] * period
    out.append(100.0 if avg_loss == 0 else 100 - 100 / (1 + avg_gain / avg_loss))
    for i in range(period + 1, len(values)):
        diff = values[i] - values[i - 1]
        avg_gain = (avg_gain * (period - 1) + max(diff, 0.0)) / period
        avg_loss = (avg_loss * (period - 1) + max(-diff, 0.0)) / period
        out.append(100.0 if avg_loss == 0 else 100 - 100 / (1 + avg_gain / avg_loss))
    return out


def signal(candles, lookback=20):
    """
    Rules (v1, to be backtested before any real-money use):
    UP   : close > SMMA5, SMMA5 rising, 50 <= RSI7 < 70 and RSI rising,
           bullish candle, and NOT buying straight into recent resistance
           unless the candle closed above that resistance.
    DOWN : mirror image.
    WAIT : everything else. No trade is a valid signal.
    """
    if len(candles) < max(lookback, 15):
        return "WAIT", ["Not enough candles yet (need at least 20)."]

    closes = [c.close for c in candles]
    ma = smma(closes, 5)
    r = rsi(closes, 7)
    last, prev = candles[-1], candles[-2]
    reasons = []

    if ma[-1] is None or ma[-2] is None or r[-1] is None or r[-2] is None:
        return "WAIT", ["Indicators not ready yet."]

    ma_rising = ma[-1] > ma[-2]
    ma_falling = ma[-1] < ma[-2]
    # Flat SMMA = sideways market, where 1-minute signals fail most.
    recent_range = max(c.high for c in candles[-lookback:]) - min(c.low for c in candles[-lookback:])
    ma_slope = abs(ma[-1] - ma[-4]) if ma[-4] is not None else 0
    if recent_range > 0 and ma_slope < recent_range * 0.02:
        return "WAIT", ["SMMA 5 is flat: sideways market, skip."]

    resistance = max(c.high for c in candles[-lookback:-1])
    support = min(c.low for c in candles[-lookback:-1])
    near_resistance = resistance - last.close < recent_range * 0.05
    near_support = last.close - support < recent_range * 0.05
    broke_resistance = last.close > resistance
    broke_support = last.close < support

    bullish = last.close > last.open
    bearish = last.close < last.open

    if last.close > ma[-1] and ma_rising and bullish:
        reasons.append("Price above rising SMMA 5 with a bullish candle.")
        if not (50 <= r[-1] < 70):
            return "WAIT", reasons + [f"RSI 7 is {r[-1]:.1f}: outside the 50-70 buy zone."]
        if r[-1] <= r[-2]:
            return "WAIT", reasons + ["RSI 7 is not rising."]
        if near_resistance and not broke_resistance:
            return "WAIT", reasons + [
                f"Price is at resistance ({resistance:.4f}) without a breakout close. "
                "Buying here is buying into a wall."
            ]
        return "UP", reasons + [f"RSI 7 {r[-1]:.1f} and rising."]

    if last.close < ma[-1] and ma_falling and bearish:
        reasons.append("Price below falling SMMA 5 with a bearish candle.")
        if not (30 < r[-1] <= 50):
            return "WAIT", reasons + [f"RSI 7 is {r[-1]:.1f}: outside the 30-50 sell zone."]
        if r[-1] >= r[-2]:
            return "WAIT", reasons + ["RSI 7 is not falling."]
        if near_support and not broke_support:
            return "WAIT", reasons + [
                f"Price is at support ({support:.4f}) without a breakdown close. "
                "Selling here is selling into a floor."
            ]
        return "DOWN", reasons + [f"RSI 7 {r[-1]:.1f} and falling."]

    return "WAIT", ["No clean SMMA 5 + RSI 7 setup on the last candle."]


"""
Telegram signal bot for the 1-minute OTC SMMA 5 + RSI 7 strategy.

Signal / paper-trading only. It does not connect to Quotex and
does not place trades.

No external dependencies: Python standard library only, so it runs
cleanly on Render, a VPS, or your own computer.

Setup:
  1. Create a bot with @BotFather on Telegram and copy its token.
  2. Set the token as an environment variable (never paste it in chat):
       TELEGRAM_BOT_TOKEN=123456:ABC...
     Optional, recommended: only allow your own chat:
       ALLOWED_CHAT_IDS=123456789
     (Send /start to the bot first; it replies with your chat ID.)
  3. Run:  python3 telegram_bot.py

How to get a signal:
  - Send the bot a CSV file of 1-minute candles
    (columns: timestamp,open,high,low,close), or
  - Send: /prices 55.040,55.042,55.041,...  (at least 20 closes,
    oldest first). This is approximate: open/high/low are estimated
    from closes, so a real OHLC CSV is better.
  - /demo  shows a worked example
  - /rules shows the strategy rules
"""
import csv
import io
import json
import os
import time
import urllib.request
import urllib.error


API = "https://api.telegram.org/bot{token}/{method}"

RULES = (
    "Strategy: 1-minute OTC, SMMA 5 + RSI 7 (70/30)\n\n"
    "UP only if: price above rising SMMA 5, bullish candle, "
    "RSI 7 between 50-70 and rising, and not buying into recent "
    "resistance without a breakout close.\n"
    "DOWN is the mirror image (RSI 7 between 30-50 and falling).\n"
    "WAIT in sideways markets and everywhere else.\n\n"
    "At 93% payout you must win over 51.8% just to break even. "
    "Demo/paper-trade at least 100 signals first. Fixed small stake, "
    "no martingale, stop after 2-3 losses in a day.\n"
    "No signal guarantees a win. This bot never places trades."
)

HELP = (
    "Send me a CSV of 1-minute candles "
    "(timestamp,open,high,low,close), or:\n"
    "/prices 55.040,55.042,...  (20+ closes, oldest first)\n"
    "/demo - worked example\n"
    "/rules - strategy rules\n"
    "/help - this message"
)


def format_result(direction, reasons):
    icon = {"UP": "🟢", "DOWN": "🔴", "WAIT": "⚪"}.get(direction, "")
    lines = [f"{icon} Signal for next 1-minute candle: {direction}"]
    lines += [f"- {r}" for r in reasons]
    lines.append("Paper-trade first. No signal guarantees a win.")
    return "\n".join(lines)


def candles_from_closes(closes):
    """Approximate candles from closes only (open = previous close)."""
    candles = []
    prev = closes[0]
    for i, close in enumerate(closes):
        candles.append(Candle(str(i), prev, max(prev, close), min(prev, close), close))
        prev = close
    return candles


def candles_from_csv_text(text):
    rows = list(csv.DictReader(io.StringIO(text)))
    return [
        Candle(row["timestamp"], float(row["open"]), float(row["high"]),
               float(row["low"]), float(row["close"]))
        for row in rows
    ]


def demo_candles():
    closes = [55.040 + i * 0.001 for i in range(18)] + [55.058, 55.056, 55.058, 55.0599]
    return candles_from_closes(closes)


class Telegram:
    def __init__(self, token):
        self.token = token

    def call(self, method, payload=None, timeout=35):
        url = API.format(token=self.token, method=method)
        data = json.dumps(payload or {}).encode()
        req = urllib.request.Request(
            url, data=data, headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode())

    def send(self, chat_id, text):
        return self.call("sendMessage", {"chat_id": chat_id, "text": text})

    def download(self, file_id):
        info = self.call("getFile", {"file_id": file_id})
        path = info["result"]["file_path"]
        url = f"https://api.telegram.org/file/bot{self.token}/{path}"
        with urllib.request.urlopen(url, timeout=35) as resp:
            return resp.read().decode("utf-8", errors="replace")


def handle_message(tg, message, allowed_chat_ids):
    chat_id = message["chat"]["id"]
    if allowed_chat_ids and chat_id not in allowed_chat_ids:
        tg.send(chat_id, "This is a private bot.")
        return

    text = (message.get("text") or "").strip()

    if text.startswith("/start"):
        tg.send(chat_id, f"Hello! Your chat ID is {chat_id}.\n\n{HELP}")
    elif text.startswith("/help"):
        tg.send(chat_id, HELP)
    elif text.startswith("/rules"):
        tg.send(chat_id, RULES)
    elif text.startswith("/demo"):
        direction, reasons = signal(demo_candles())
        tg.send(chat_id, "Demo (rising price into resistance, like the "
                         "USD/EGP OTC chart):\n" + format_result(direction, reasons))
    elif text.startswith("/prices"):
        try:
            closes = [float(x) for x in text[len("/prices"):].replace(" ", "").split(",") if x]
            if len(closes) < 20:
                raise ValueError
        except ValueError:
            tg.send(chat_id, "Send at least 20 closes, oldest first, e.g.\n"
                             "/prices 55.040,55.042,55.041,...")
            return
        direction, reasons = signal(candles_from_closes(closes))
        tg.send(chat_id, format_result(direction, reasons) +
                "\nNote: closes-only mode estimates open/high/low. "
                "An OHLC CSV is more accurate.")
    elif "document" in message:
        try:
            csv_text = tg.download(message["document"]["file_id"])
            candles = candles_from_csv_text(csv_text)
            direction, reasons = signal(candles)
            tg.send(chat_id, format_result(direction, reasons))
        except Exception:
            tg.send(chat_id, "I could not read that file. Send a CSV with "
                             "columns: timestamp,open,high,low,close")
    else:
        tg.send(chat_id, HELP)



# --- Render Web Service fix: bind a port so Render does not kill the bot ---
# A Telegram polling bot receives no web traffic, but Render Web Services
# require an open port. This tiny server answers health checks on $PORT.
# Note: free Render web services still sleep after inactivity, so a
# Background Worker (paid) is more reliable for an always-on bot.
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

class _Health(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"OTC signal bot is running")
    def log_message(self, *args):
        pass

def _start_health_server():
    port = int(os.environ.get("PORT", "10000"))
    HTTPServer(("0.0.0.0", port), _Health).serve_forever()

threading.Thread(target=_start_health_server, daemon=True).start()
# --- End Render port fix ---


def main():
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    if not token:
        raise SystemExit(
            "Set TELEGRAM_BOT_TOKEN first (from @BotFather). "
            "Do not paste the token in chat.")
    allowed = {
        int(x) for x in os.environ.get("ALLOWED_CHAT_IDS", "").replace(" ", "").split(",") if x
    }
    tg = Telegram(token)
    print("Telegram signal bot running. Press Ctrl+C to stop.", flush=True)
    offset = None
    while True:
        try:
            payload = {"timeout": 30}
            if offset is not None:
                payload["offset"] = offset
            updates = tg.call("getUpdates", payload).get("result", [])
            for update in updates:
                offset = update["update_id"] + 1
                if "message" in update:
                    handle_message(tg, update["message"], allowed)
        except urllib.error.URLError as exc:
            print(f"Network error, retrying in 5s: {exc}")
            time.sleep(5)
        except KeyboardInterrupt:
            print("Stopped.")
            return


if __name__ == "__main__":
    main()
