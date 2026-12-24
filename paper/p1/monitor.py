"""P1 sanal izleme. Yalnızca Binance halka açık GET uçları kullanılır."""
import argparse
import concurrent.futures
import datetime as dt
import json
import math
import os
import subprocess
import time
from pathlib import Path

SYMBOLS = ("BTCUSDT", "ETHUSDT", "SOLUSDT")
FEE = 0.001
SLIP = 0.0005
CAP = 10
P1_MIN = 10

def get(path):
    raw = subprocess.check_output(["curl", "-fsS", "--max-time", "18",
                                  "https://api.binance.com/api/v3/" + path])
    return json.loads(raw)

def gate(value, minimum):
    if value <= 45:
        return "45 USDT sınırı"
    if CAP / (1 + FEE) < max(P1_MIN, minimum):
        return "Masraflar dahil 10 USDT sınırı"
    return "Uygun"

def inspect(symbol):
    now = time.time()
    bars = get(f"klines?symbol={symbol}&interval=1h&limit=724")
    bars = [row for row in bars if row[6] < now * 1000]
    if len(bars) < 721 or any(b[0]-a[0]!=3600000 for a,b in zip(bars,bars[1:])) or now*1000-bars[-1][6]>3605000:
        raise ValueError("Saatlik mumlarda boşluk veya gecikme var")
    closes = [float(row[4]) for row in bars]
    avg = sum(closes[-720:])/720
    trend = closes[-1] > avg and closes[-1] > closes[-721]
    quote = get("ticker/bookTicker?symbol="+symbol)
    bid, ask = float(quote["bidPrice"]), float(quote["askPrice"])
    if not 0 < bid <= ask:
        raise ValueError("Fiyat geçersiz")
    filters = get("exchangeInfo?symbol="+symbol)["symbols"][0]
    assert filters["status"]=="TRADING" and filters["isSpotTradingAllowed"]
    minimum = max(float(f.get("minNotional",0)) for f in filters["filters"])
    return dict(coin=symbol, bid=bid, ask=ask, spread=ask-bid, trend=trend,
                momentum=closes[-1]/closes[-25]-1,
                volume=all(float(row[5])>0 for row in bars[-24:]),
                minimum=minimum, decision=gate(50,minimum))

def snapshot():
    with concurrent.futures.ThreadPoolExecutor(3) as pool:
        rows=list(pool.map(inspect,SYMBOLS))
    when=dt.datetime.now(dt.timezone(dt.timedelta(hours=3)))
    result=dict(time=when.isoformat(),mode="SANAL / PAPER",balance=50,orders=[],coins=rows)
    with open("p1-"+str(when.date())+".jsonl","a") as handle:
        handle.write(json.dumps(result)+"\n")
    html='<meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1"><h1>P1 · SANAL / PAPER</h1><p>Gerçek emir kapalı · 50 USDT · 0 işlem · net 0 USDT</p><p>'+when.strftime('%d.%m.%Y %H:%M TSİ')+'</p>'
    for row in rows:
        html+=f'<p><b>{row["coin"]}</b> · alış teklifi {row["bid"]} · satış teklifi {row["ask"]} · borsa alt sınırı {row["minimum"]} USDT<br>{row["decision"]}</p>'
    Path('summary.tmp').write_text(html)
    os.replace('summary.tmp','P1-Gunluk.html')
    print(json.dumps(result),flush=True)

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--watch",action="store_true")
    watch=parser.parse_args().watch
    assert [gate(x,5) for x in (44.99,45,50)]==["45 USDT sınırı","45 USDT sınırı","Masraflar dahil 10 USDT sınırı"]
    while True:
        try:snapshot()
        except Exception as error:
            print("Veri alınamadı:",error,flush=True)
            if not watch:raise
        if not watch:break
        time.sleep(300)
