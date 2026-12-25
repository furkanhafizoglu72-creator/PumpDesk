"""PumpDesk | Spot paper trading. Run with Python 3.10+; no keys or orders."""

import html
import json
import math
import sys
import time
import webbrowser
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, build_opener

HOST = "data-api.binance.vision"
COINS = ("BTC", "ETH", "SOL")
HOUR = 3600000
FEE, SLIP = 0.001, 0.0005
ROOT = Path(__file__).resolve().parent / "PumpDesk_Sanal"
STATE = ROOT / "portfoy.json"
PANEL = ROOT / "panel.html"


class PublicOnly(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        raise OSError("Unexpected redirect")


def read(endpoint, **params):
    if endpoint not in ("klines", "exchangeInfo", "time"):
        raise ValueError(endpoint)
    url = f"https://{HOST}/api/v3/{endpoint}"
    if params:
        url += "?" + urlencode(params)
    with build_opener(PublicOnly()).open(url, timeout=25) as response:
        return json.loads(response.read())


def series(coin):
    return read("klines", symbol=coin + "USDT", interval="1h", limit=800)


def fetch():
    symbols = json.dumps([x + "USDT" for x in COINS], separators=(",", ":"))
    with ThreadPoolExecutor(5) as pool:
        clock = pool.submit(read, "time")
        rules = pool.submit(read, "exchangeInfo", symbols=symbols)
        bars = dict(zip(COINS, pool.map(series, COINS), strict=True))
    now = clock.result()["serverTime"]
    if abs(now - time.time() * 1000) > 90000:
        raise ValueError("Saat veya veri güncel değil")
    return now, bars, {x["symbol"][:-4]: x for x in rules.result()["symbols"]}


def fresh():
    return {
        "mode": "paper-v1",
        "cash": 80.0,
        "lots": {},
        "next": {},
        "last": None,
        "base": 80.0,
        "halt": False,
        "log": [],
    }


def validate(rows, hour):
    if len(rows) != 800:
        raise ValueError("Eksik veri")
    for i, row in enumerate(rows):
        o, h, low, c, v = map(float, row[1:6])
        if row[0] != (hour + i - 799) * HOUR or row[6] != row[0] + HOUR - 1:
            raise ValueError("Eksik veya eski mum")
        if not (0 < low <= min(o, c) <= max(o, c) <= h < math.inf and 0 <= v < math.inf):
            raise ValueError("Geçersiz fiyat")


def trend(rows):
    closes = [float(x[4]) for x in rows[:-1]]
    avg = sum(closes[-720:]) / 720
    return closes[-1] > avg > sum(closes[-744:-24]) / 720


def signal(bars, coin):
    rows = bars[coin]
    if not trend(bars["BTC"]):
        return "BTC trendi zayıf"
    if not trend(rows):
        return "Trend zayıf"
    if min(float(x[5]) for x in rows[-25:-1]) <= 0:
        return "Hacim yok"
    if float(rows[-2][4]) <= float(rows[-26][4]):
        return "24 saatlik ivme zayıf"
    return "Uygun"


def equity(state, prices):
    return state["cash"] + sum(p["qty"] * prices[k] for k, p in state["lots"].items())


def close_price(p, row, hour):
    o, hi, low = map(float, row[1:4])
    # The entry may occur after the candle opened. Its earlier range
    # cannot establish a post-entry stop or target execution.
    if hour <= p["hour"]:
        return None
    if o <= p["stop"]:
        return o, "Boşluk"
    if o >= p["target"]:
        return p["target"], "Hedef"
    if hour - p["hour"] >= 336:
        return o, "14 gün"
    if low <= p["stop"]:
        return p["stop"], "Stop"
    if hi >= p["target"]:
        return p["target"], "Hedef"
    return None


def settle(state, bars, idx, hour):
    for coin, p in list(state["lots"].items()):
        out = close_price(p, bars[coin][idx], hour)
        if out:
            price, reason = out
            fill = price * (1 - SLIP)
            amount = p["qty"] * fill
            net = amount * (1 - FEE)
            state["cash"] += net
            state["next"][coin] = hour + 25
            state["log"].append([hour, coin, reason, fill, p["qty"], amount * FEE, net - p["cost"]])
            del state["lots"][coin]
    prices = {k: float(bars[k][idx][4]) for k in COINS}
    value = equity(state, prices)
    state["halt"] |= value <= state["base"] * 0.95
    if (hour + 1) % 24 == 0:
        state.update(base=value, halt=False)


def buy(state, coin, price, rule, hour, *, value):
    if state["halt"] or state["cash"] < 10.5 or value * 0.4 < 10.5 or len(state["lots"]) >= 3:
        return "Risk sınırı"
    if rule["status"] != "TRADING" or not rule["isSpotTradingAllowed"]:
        return "Spot kapalı"
    filters = {x["filterType"]: x for x in rule["filters"]}
    lot = filters["LOT_SIZE"]
    step = float(lot["stepSize"])
    minimum = float((filters.get("NOTIONAL") or filters["MIN_NOTIONAL"])["minNotional"])
    fill = price * (1 + SLIP)
    qty = math.floor(10.5 / (fill * (1 + FEE) * step)) * step
    amount = qty * fill
    if not float(lot["minQty"]) <= qty <= float(lot["maxQty"]) or amount < max(10, minimum):
        return "Minimum tutar"
    cost = amount * (1 + FEE)
    state["cash"] -= cost
    state["lots"][coin] = {
        "qty": qty,
        "stop": price * 0.90,
        "target": price * 1.06,
        "hour": hour,
        "cost": cost,
    }
    state["log"].append([hour, coin, "Alım", fill, qty, amount * FEE, None])
    return "Sanal alım"


def advance(state, now, bars, rules):
    hour = now // HOUR
    for k in COINS:
        validate(bars[k], hour)
    last = state["last"]
    if last is not None and not 0 <= hour - last <= 799:
        raise ValueError("Geçmiş aralığı yetersiz veya saat geri gitti")
    if last is not None:
        for t in range(last, hour):
            settle(state, bars, 799 + t - hour, t)
    prices = {k: float(bars[k][-1][4]) for k in COINS}
    value = equity(state, prices)
    state["halt"] |= value <= state["base"] * 0.95
    notes = decisions(state, now, bars, rules, prices=prices, value=value)
    state["last"] = hour
    return prices, notes


def decisions(state, now, bars, rules, *, prices, value):
    hour = now // HOUR
    last = state["last"]
    notes = {}
    for k in COINS:
        note = signal(bars, k)
        if k in state["lots"]:
            note = "Açık"
        elif hour < state["next"].get(k, 0):
            note = "Bekleme süresi"
        elif state["halt"]:
            note = "Günlük durdurma"
        elif note == "Uygun":
            note = "Sinyal saati bekleniyor"
            if last != hour and hour % 4 == 0 and now % HOUR < 180000:
                note = buy(state, k, prices[k], rules[k], hour, value=value)
        notes[k] = note
    return notes


def stamp(ms):
    return datetime.fromtimestamp(ms / 1000, timezone(timedelta(hours=3))).strftime(
        "%d.%m.%Y %H:%M:%S"
    )


def save(path, data):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(data, encoding="utf-8")
    tmp.replace(path)


def display(state, now, prices, notes):
    value = equity(state, prices)
    lines = [
        stamp(now) + " TSİ | Binance Spot",
        f"Toplam {value:.2f} USDT   Net {value - 80:+.2f}   Nakit {state['cash']:.2f}",
    ]
    for k in COINS:
        p = state["lots"].get(k)
        detail = f" | Stop {p['stop']:.3f} • Hedef {p['target']:.3f}" if p else ""
        lines.append(f"{k}  {prices[k]:,.3f}   {notes[k]}" + detail)
    lines.append("Sonraki sinyal kontrolü " + stamp((now // (4 * HOUR) + 1) * 4 * HOUR))
    lines.append("Saatlik kapanışta çıkış • Günlük kayıp sınırı %5 • 80 USDT başlangıç")
    lines.append("İşlem günlüğü • Saatler mum başlangıcıdır")
    for ts, k, why, fill, qty, fee, pnl in reversed(state["log"][-40:]):
        net = "" if pnl is None else f" | Net {pnl:+.4f}"
        lines.append(
            f"{stamp(ts * HOUR)} {k} {why} {qty:.6f} x {fill:.4f} | Komisyon {fee:.4f}" + net
        )
    if not state["log"]:
        lines.append("Henüz işlem yok")
    return lines


def panel(lines):
    print("PUMPDESK | SANAL MOD | GERÇEK EMİR KAPALI", *lines, sep="\n", flush=True)
    save(
        PANEL,
        """<!doctype html><html lang=tr><meta charset=utf-8>
<meta name=viewport content="width=device-width,initial-scale=1">
<meta http-equiv=refresh content=30><title>PumpDesk • Sanal</title>
<style>body{background:#0c1620;color:#edf5ff;margin:6% auto;width:92%;
max-width:720px;font:16px/1.5 system-ui}b{color:#5aecbd;letter-spacing:1px}
p{background:#152637;padding:14px;border-radius:12px}
p:nth-of-type(2){font-size:21px;color:#5aecbd}small{color:#aabccc}</style>
<b>PUMPDESK / SANAL MOD</b><h1>Spot portföy</h1>
<small>Gerçek emir kapalı · Son güncelleme saatini kontrol et.
Program kapanırsa veriler yenilenmez.</small>"""
        + "".join("<p>" + html.escape(x) + "</p>" for x in lines),
    )


def tick():
    state = json.loads(STATE.read_text(encoding="utf-8")) if STATE.exists() else fresh()
    if state["mode"] != "paper-v1":
        raise ValueError("Kayıt farklı sürüme ait")
    now, bars, rules = fetch()
    prices, notes = advance(state, now, bars, rules)
    save(STATE, json.dumps(state, ensure_ascii=False, allow_nan=False))
    panel(display(state, now, prices, notes))


def main():
    ROOT.mkdir(exist_ok=True)
    once = "--once" in sys.argv
    opened = False
    while True:
        try:
            tick()
            if not opened and not once:
                webbrowser.open(PANEL.as_uri())
                opened = True
        except Exception as exc:
            panel([stamp(time.time() * 1000), "Tarama başarısız • İşlem yapılmadı", str(exc)])
            if once:
                raise
        if once:
            break
        time.sleep(60)


if __name__ == "__main__":
    main()
