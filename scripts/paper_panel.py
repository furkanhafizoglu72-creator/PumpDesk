"""Read-only Streamlit panel. Public market data only; no orders or wallets."""
import json
import urllib.request
from pathlib import Path
import streamlit as st

st.set_page_config(page_title="PumpDesk Paper",layout="wide")
st.title("PumpDesk | Sanal portföy")
st.warning("Sadece araştırma ve sanal para. Cüzdan, API anahtarı ve gerçek emir bağlantısı yok.")
st.caption("Piyasa sıralaması güncel halka açık veridir; portföy ise yüklenen tarihsel test raporudur. Birbirine bağlı canlı işlem motoru değildir.")

@st.cache_data(ttl=60)
def ranking():
    def get(path):
        with urllib.request.urlopen("https://api.binance.com/api/v3/"+path,timeout=15) as r:
            return json.load(r)
    info=get("exchangeInfo")
    allowed={x["symbol"] for x in info["symbols"] if x["quoteAsset"]=="USDT" and x["status"]=="TRADING" and x.get("isSpotTradingAllowed")}
    rows=[x for x in get("ticker/24hr") if x["symbol"] in allowed]
    rows=sorted(rows,key=lambda x:float(x["quoteVolume"]),reverse=True)[:50]
    return [{"Parite":x["symbol"],"24s değişim %":float(x["priceChangePercent"]),"24s hacim USDT":float(x["quoteVolume"]),"Son fiyat":float(x["lastPrice"])} for x in rows]

st.subheader("Piyasa sıralaması")
st.caption("Hacme göre ilk 50 aktif spot USDT paritesi; stablecoin ve tokenlaştırılmış varlıklar dahil olabilir. Bu bir V3 fırsat puanı veya alım sinyali değildir.")
if st.button("Piyasa verisini yenile"):
    ranking.clear()
try:
    st.dataframe(ranking(),use_container_width=True,hide_index=True)
except Exception as e:
    st.error("Piyasa verisi alınamadı. Örnek veri gösterilmiyor.")
st.subheader("Sanal portföy raporu")
upload=st.file_uploader("V3 JSON raporu",type=["json"])
try:
    raw=upload.getvalue() if upload else Path("/tmp/v3-report.json").read_bytes() if Path("/tmp/v3-report.json").exists() else None
    if raw is None:
        st.info("Henüz rapor yok. Bakiye ve pozisyon bilgisi bilinmiyor.")
    else:
        report=json.loads(raw)
        if report.get("mode")!="research_prototype":
            raise ValueError("V3 report required")
        r=report["normal"]
        st.caption("Kaynak: "+(upload.name if upload else "/tmp/v3-report.json")+" | Tarihsel simülasyon, canlı bakiye değil.")
        a,b,c=st.columns(3)
        a.metric("Son sanal bakiye",f'{float(r["final"]):.2f} USDT')
        b.metric("Net getiri",f'{float(r["return_pct"]):.2f}%')
        c.metric("Kapanan pozisyon",int(r["trades"]))
        st.subheader("Açık pozisyonlar")
        st.info("V3 test sonunda tüm pozisyonları kapatır. Canlı sanal pozisyon takibi henüz bağlı değil.")
        st.subheader("İşlem geçmişi")
        st.dataframe(r["trade_log"],use_container_width=True,hide_index=True)
        st.subheader("Karşılaştırma")
        st.dataframe([{"Senaryo":"Nakit","USDT":r["cash_benchmark"]},{"Senaryo":"BTC al-tut","USDT":r["btc_benchmark"]},{"Senaryo":"V3","USDT":r["final"]},{"Senaryo":"V3 çift maliyet","USDT":report["stress"]["final"]}],hide_index=True)
except (ValueError,KeyError,TypeError,OSError) as e:
    st.error("Rapor okunamadı veya V3 biçimine uygun değil.")
