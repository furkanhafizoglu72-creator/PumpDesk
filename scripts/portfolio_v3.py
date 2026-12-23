"""Offline shared-cash portfolio research prototype. No exchange orders."""
import argparse
import csv
import json
import math
from pathlib import Path

def load(folder):
    data = {}
    for p in sorted(Path(folder).glob("*USDT.csv")):
        with p.open() as f:
            rows = [(int(r[0]), *map(float, (r[1], r[2], r[3], r[4], r[7]))) for r in csv.reader(f)]
        if len(rows) < 50 or any(not all(map(math.isfinite, r)) or min(r[1:5]) <= 0 or r[5]<0 or r[3]>min(r[1],r[4]) or r[2]<max(r[1],r[4]) for r in rows):
            raise ValueError(f"Invalid bars: {p}")
        if any(b[0]-a[0]!=3600000 for a,b in zip(rows,rows[1:])):
            raise ValueError(f"Gap or duplicate: {p}")
        data[p.stem]=rows
    if len(data)!=50 or "BTCUSDT" not in data:
        raise ValueError("Exactly 50 aligned assets including BTC required")
    ref=[r[0] for r in data["BTCUSDT"]]
    if any([r[0] for r in rows]!=ref for rows in data.values()):
        raise ValueError("Unaligned timestamps")
    return data

def run(data, start, minimums, mult=1):
    cash=80.
    pos={}
    log=[]
    fee=.001*mult
    slip=.0005*mult
    peak=cash
    dd=0.
    btc=data["BTCUSDT"]
    end=len(btc)
    def features(s,i):
        r=data[s][i-48:i]
        c=[x[4] for x in r]
        v=[x[5] for x in r]
        trend=(sum(c[-12:])/12)/(sum(c)/48)-1
        mom=c[-1]/c[-24]-1
        avg=sum(v[:-1])/47
        return trend,mom,v[-1]/avg if avg else 0
    def sell(s,i,price,reason):
        nonlocal cash
        q,cost,stop,added=pos.pop(s)
        proceeds=q*price*(1-slip)*(1-fee)
        cash+=proceeds
        log.append(dict(symbol=s,time=data[s][i][0],reason=reason,pnl=proceeds-cost,entry_cost=cost,exit_price=price))
    for i in range(start,end):
        bt,bm,_=features("BTCUSDT",i)
        bull=bt>0
        ranks=[]
        for s in data:
            t,m,v=features(s,i)
            if bull and t>0 and m>0 and v>=1.5:
                score=.35*min(t/.05,1)+.30*min(v/3,1)+.20*min(m/.10,1)+.15*max(-1,min((m-bm)/.10,1))
                ranks.append((score,s))
        ranks.sort(reverse=True)
        exited=set()
        for s in list(pos):
            q,cost,stop,added=pos[s]
            o=data[s][i][1]
            if o<=stop or not bull or features(s,i)[0]<=0 or i==end-1:
                sell(s,i,o,"gap_stop" if o<=stop else "btc_filter" if not bull else "trend_exit" if features(s,i)[0]<=0 else "end")
                exited.add(s)
        if i<end-1:
            for score,s in ranks:
                if s in exited:
                    continue
                equity=cash+sum(q*data[k][i][1] for k,(q,c,st,a) in pos.items())
                o=data[s][i][1]
                if s in pos:
                    q,c,st,a=pos[s]
                    if a or q*o*(1-slip)*(1-fee)<=c:
                        continue
                    budget=min(cash,.40*equity-q*o,.10*equity)
                else:
                    if len(pos)>=3:
                        continue
                    budget=min(cash,.30*equity)
                    q=c=0
                    st=0
                if budget*(1-fee)/(1+slip)<minimums[s]:
                    continue
                newq=budget*(1-fee)/(o*(1+slip))
                cash-=budget
                pos[s]=(q+newq,c+budget,max(st,o*(1+slip)*.95),q>0)
        for s in list(pos):
            q,c,st,a=pos[s]
            if data[s][i][3]<=st:
                sell(s,i,min(st,data[s][i][1]),"intrabar_stop")
            else:
                pos[s]=(q,c,max(st,data[s][i][4]*.95),a)
        equity=cash+sum(q*data[s][i][4] for s,(q,c,st,a) in pos.items())
        peak=max(peak,equity)
        dd=max(dd,1-equity/peak)
    benchmark=80*(1-fee)**2*(1-slip)/(1+slip)*btc[-1][1]/btc[start][1]
    return dict(final=cash,return_pct=(cash/80-1)*100,drawdown_pct=dd*100,trades=len(log),cash_benchmark=80,btc_benchmark=benchmark,losses=[x for x in log if x["pnl"]<0],trade_log=log)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder")
    p.add_argument("--minimums",required=True,help="JSON symbol-to-minimum-notional mapping")
    p.add_argument("--output",required=True)
    p.add_argument("--start",type=int,default=48)
    args=p.parse_args()
    data=load(args.folder)
    mins=json.loads(Path(args.minimums).read_text())
    if any(s not in mins or not math.isfinite(float(mins[s])) or float(mins[s])<=0 for s in data):
        raise ValueError("Positive minimum notional required for every asset")
    if not 48<=args.start<len(data["BTCUSDT"])-1:
        raise ValueError("Invalid start")
    mins={s:float(mins[s]) for s in data}
    report={"mode":"research_prototype","normal":run(data,args.start,mins),"stress":run(data,args.start,mins,2)}
    Path(args.output).write_text(json.dumps(report,indent=2))
    print(json.dumps({k:{a:b for a,b in v.items() if a not in ("losses","trade_log")} for k,v in report.items() if isinstance(v,dict)},indent=2))
if __name__=="__main__":
    main()
