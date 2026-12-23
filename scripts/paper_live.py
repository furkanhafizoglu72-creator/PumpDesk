import json,time,urllib.request,math
from pathlib import Path
import streamlit as st
st.set_page_config(page_title="PumpDesk Live Paper")
st.title("PumpDesk — Canlı sanal deneme")
st.warning("Gerçek piyasa verisi, tamamen sanal işlemler. Kârlılığı doğrulanmamış prototip.")
P=Path.home()/".pumpdesk-paper-v4.json"
def get(p):
    with urllib.request.urlopen("https://api.binance.com/api/v3/"+p,timeout=10) as r:
        return json.load(r)
@st.fragment(run_every=60)
def panel():
    state=json.loads(P.read_text()) if P.exists() else {"cash":80.,"pos":{},"log":[],"last":0}
    try:
        info=get("exchangeInfo")
        allowed={x["symbol"]:x for x in info["symbols"] if x["quoteAsset"]=="USDT" and x["status"]=="TRADING" and x.get("isSpotTradingAllowed")}
        ticks={x["symbol"]:x for x in get("ticker/24hr") if x["symbol"] in allowed}
        symbols=sorted(ticks,key=lambda s:float(ticks[s]["quoteVolume"]),reverse=True)[:50]
        prices={s:float(ticks[s]["lastPrice"]) for s in ticks}
        features={}
        now=int(time.time()*1000)
        for s in set(symbols)|set(state["pos"])|{"BTCUSDT"}:
            bars=[r for r in get("klines?symbol="+s+"&interval=1h&limit=50") if int(r[6])<now]
            if len(bars)<48 or now-int(bars[-1][6])>3700000:
                raise ValueError("Missing or stale candles")
            c=[float(r[4]) for r in bars[-48:]]
            v=[float(r[7]) for r in bars[-48:]]
            features[s]=(sum(c[-12:])/12/(sum(c)/48)-1,c[-1]/c[-24]-1,v[-1]/max(sum(v[:-1])/47,1e-12))
        bull=features["BTCUSDT"][0]>0
        ranks=sorted([(s,.35*min(t/.05,1)+.30*min(v/3,1)+.20*min(m/.1,1)+.15*max(-1,min((m-features["BTCUSDT"][1])/.1,1))) for s,(t,m,v) in features.items() if s in symbols and t>0 and m>0 and v>=1.5],key=lambda x:x[1],reverse=True)
        if time.time()-state["last"]>=55:
            exited=set()
            for s,p in list(state["pos"].items()):
                price=prices[s]
                p["stop"]=max(p["stop"],price*.95)
                if price<=p["stop"] or not bull or features[s][0]<=0:
                    proceeds=p["qty"]*price*.9995*.999
                    state["cash"]+=proceeds
                    state["log"].append({"time":now,"symbol":s,"side":"SELL","price":price,"pnl":proceeds-p["cost"]})
                    del state["pos"][s]
                    exited.add(s)
            if bull:
                for s,score in ranks:
                    if s in exited or s in state["pos"] or len(state["pos"])>=3: continue
                    equity=state["cash"]+sum(p["qty"]*prices[k] for k,p in state["pos"].items())
                    budget=min(state["cash"],equity*.30)
                    minimum=max([float(f.get("minNotional",0)) for f in allowed[s]["filters"] if f["filterType"] in ("MIN_NOTIONAL","NOTIONAL")]+[10])
                    if budget*.999/1.0005<minimum: continue
                    price=prices[s]*1.0005
                    qty=budget*.999/price
                    state["cash"]-=budget
                    state["pos"][s]={"qty":qty,"cost":budget,"stop":price*.95}
                    state["log"].append({"time":now,"symbol":s,"side":"BUY","price":price,"cost":budget})
            state["last"]=time.time()
            tmp=P.with_suffix(".tmp")
            tmp.write_text(json.dumps(state))
            tmp.replace(P)
        equity=state["cash"]+sum(p["qty"]*prices[s] for s,p in state["pos"].items())
        st.metric("Sanal toplam",f"{equity:.2f} USDT")
        st.metric("Nakit",f'{state["cash"]:.2f} USDT')
        st.write("BTC filtresi:", "Alıma açık" if bull else "Alım yasak")
        st.caption("Son tarama: "+time.strftime("%Y-%m-%d %H:%M:%S UTC",time.gmtime()))
        st.subheader("Fırsat sıralaması")
        st.dataframe([{"Coin":s,"Puan":round(v,3)} for s,v in ranks])
        st.subheader("Açık pozisyonlar")
        st.dataframe([{"Coin":s,**p,"PnL":p["qty"]*prices[s]*.9995*.999-p["cost"]} for s,p in state["pos"].items()])
    except Exception as e:
        st.error("Tarama başarısız; yeni işlem yok: "+str(e))
    st.subheader("Sanal işlem geçmişi")
    st.dataframe(state["log"][-100:])
    st.caption("Tek oturum kullanın. Panel açıkken tarar; stoplar tarama anında simüle edilir. Lot adımı, pozisyona ekleme ve tam risk motoru henüz yok.")
panel()
