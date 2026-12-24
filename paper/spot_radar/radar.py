"""Python 3.10+ ve curl. Yalnızca halka açık Binance GET çağrıları."""
import json,subprocess,time,math,csv,datetime
from urllib.parse import quote
from decimal import Decimal as D
coins='BTC ETH SOL ZEC XRP HYPE ENA BNB NEAR DOGE STRK TRX WLD PUMP HOME UNI LTC PEPE ADA DIA TAO SUI ARB ZIL LINK BMT ONDO INJ MMT AVAX AAVE XPL RVN TLM SKY HBAR ARPA NOT QNT FET BCH XLM ALGO DOT ATOM FIL OP ETC SEI APT'.split()
syms=[x+'USDT' for x in coins]
def get(endpoint):
 url='https://api.binance.com/api/v3/'+endpoint+'?symbols='+quote(json.dumps(syms,separators=(',',':')))
 return json.loads(subprocess.check_output(['curl','-fsS','--max-time','12',url]))

def collect():
    import email.utils
    import tempfile
    rules = {x['symbol']: x for x in get('exchangeInfo')['symbols']}
    if len(rules)!=50 or not all(x['status']=='TRADING' and x['isSpotTradingAllowed'] for x in rules.values()):
        raise ValueError("Spot paritelerini kontrol et")
    json.dump(rules,open("rules.json","w"))
    url="https://api.binance.com/api/v3/ticker/bookTicker?symbols="+quote(json.dumps(syms,separators=(',',':')))
    start=time.time()
    print(start,flush=True)
    with open("quotes.jsonl","w") as out, tempfile.NamedTemporaryFile() as headers:
        while time.time()-start<600:
            try:
                raw=subprocess.check_output(["curl","-fsS","--max-time","8","-D",headers.name,url])
                stamp=next(x[5:].strip() for x in open(headers.name) if x.lower().startswith("date:"))
                now=time.time()
                if abs(now-email.utils.parsedate_to_datetime(stamp).timestamp())>8 or now-start>600:
                    continue
                quotes={x["symbol"]:[float(x[f]) for f in ("bidPrice","askPrice","bidQty","askQty")] for x in json.loads(raw)}
                if set(quotes)==set(syms) and all(0<v[0]<=v[1] for v in quotes.values()):
                    print(json.dumps([now-start,quotes]),file=out,flush=True)
                    report()
            except (ValueError, subprocess.SubprocessError, StopIteration):
                print("Ölçüm atlandı",flush=True)
            time.sleep(1)

def fill(symbol, quote, rules, quantity=None):
    bid, ask, depth_bid, depth_ask = map(lambda x:D(str(x)),quote)
    buying = quantity is None
    price = ask if buying else bid
    filters = {x["filterType"]:x for x in rules[symbol]["filters"]}
    lot = filters["LOT_SIZE"]
    step = D(lot["stepSize"])
    effective = price * (D("1.0005") if buying else D("0.9995"))
    if buying:
        quantity = D(20) // (effective * D("1.001") * step) * step
    if quantity > (depth_ask if buying else depth_bid):
        return None
    if not D(lot["minQty"]) <= quantity <= D(lot["maxQty"]) or quantity % step:
        return None
    size = filters["NOTIONAL"]
    if not D(size["minNotional"]) <= price * quantity <= D(size["maxNotional"]):
        return None
    fee = effective * quantity * D("0.001")
    cash = effective * quantity + (fee if buying else -fee)
    return dict(quantity=quantity,price=price,fee=fee,cash=cash,
                slip=abs(price-effective)*quantity,half_spread=(ask-bid)*quantity/2)


def simulate(samples,rules):
    cash = D(50)
    positions = {}
    orders = []
    pending = []
    reasons = {}
    last = {}
    for i,(t,quotes) in enumerate(samples):
        for symbol,(entry,opened) in list(positions.items()):
            bid = D(str(quotes[symbol][0]))
            change = bid/entry["price"]-1
            reason = ("süre sonu" if t>=580 else "stop" if change<=D("-0.003")
                      else "hedef" if change>=D("0.006") else "120 sn" if t-opened>=120 else "")
            if reason:
                sale = fill(symbol,quotes[symbol],rules,entry["quantity"])
                if sale:
                    cash += sale["cash"]
                    orders.append(dict(second=t,symbol=symbol,side="SAT",reason=reason,
                                       net=sale["cash"]-entry["cash"],**sale))
                    del positions[symbol]
        reference = next((q for s,q in reversed(samples[:i]) if 60<=t-s<=75),None)
        candidates = []
        if reference:
            for symbol,(bid,ask,bsize,asize) in quotes.items():
                move = bid/reference[symbol][1]-1
                if move <= .0036:
                    reason = "yükseliş yetersiz"
                elif ask/bid > 1.0006:
                    reason = "makas geniş"
                elif min(bsize*bid,asize*ask)<40:
                    reason = "derinlik düşük"
                elif t>=550:
                    reason = "kapanış yaklaştı"
                elif symbol in positions:
                    reason = "açık pozisyon"
                else:
                    reason = "aday"
                    candidates.append((move,symbol))
                reasons[reason]=reasons.get(reason,0)+1
                last[symbol]=[move,reason]
        for signal_time,symbol in pending:
            if t-signal_time>12 or not any(k==symbol for _,k in candidates):
                continue
            entry = fill(symbol,quotes[symbol],rules)
            if entry and entry["cash"]<=cash and len(positions)<2:
                positions[symbol]=(entry,t)
                cash-=entry["cash"]
                orders.append(dict(second=t,symbol=symbol,side="AL",reason="iki ölçümde yükseliş",**entry))
        pending=[(t,k) for _,k in sorted(candidates,reverse=True) if k not in positions]
    equity=cash+sum(D(str(samples[-1][1][k][0]))*p["quantity"]*D(".9995")*D(".999")
                    for k,(p,_) in positions.items())
    return dict(mode="SANAL",equity=equity,cash=cash,open=list(positions),
                orders=orders,reasons=reasons,last=last,samples=len(samples))


def report():
    with open("quotes.jsonl") as stream:
        samples=[json.loads(line) for line in stream if line.endswith("\n")]
    result=simulate(samples,json.load(open("rules.json")))
    with open("summary.json","w") as output:
        json.dump(result,output,default=str,ensure_ascii=False)
    print(result["samples"], result["equity"],result["open"],result["reasons"],len(result["orders"]))


if __name__=="__main__":
    import sys
    if "--replay" not in sys.argv:
        import os
        folder=datetime.datetime.now().strftime("paper-%Y%m%d-%H%M%S")
        os.mkdir(folder)
        os.chdir(folder)
        collect()
    report()
