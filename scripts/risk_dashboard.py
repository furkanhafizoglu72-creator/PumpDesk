"""Local read-only dashboard for existing OHLCV research JSON reports.
Run: python -m pip install streamlit; python -m streamlit run scripts/risk_dashboard.py
No exchange connection or order execution.
"""
import json
import streamlit as st

st.set_page_config(page_title="PumpDesk", layout="wide")
st.title("PumpDesk | Research terminal")
st.warning("Offline SMA research reports only. Composite risk engine integration pending.")
files = st.file_uploader("Backtest JSON reports (BTC / ETH / SOL)", type=["json"], accept_multiple_files=True)
rows = []
for file in files:
    try:
        report = json.load(file)
        if report.get("mode") != "offline_holdout_research_only":
            raise ValueError("Unsupported report format")
        with st.expander(file.name, expanded=True):
            for key, label in [("execution", "Strategy"), ("buy_and_hold", "Buy and hold"), ("doubled_costs", "2x costs")]:
                section = report[key]
                row = {"report": file.name, "scenario": label}
                for metric in ("net_return", "max_drawdown", "sharpe", "profit_factor", "win_rate", "trade_count", "commission", "final_equity"):
                    row[metric] = section.get(metric)
                rows.append(row)
            st.json({"data": report.get("data"), "parameters": report.get("parameters"), "strategy": report.get("strategy")})
    except (ValueError, KeyError, TypeError) as exc:
        st.error(f"{file.name}: {exc}")
if rows:
    st.dataframe(rows, use_container_width=True)
    st.download_button("Export comparison", json.dumps(rows, indent=2), "comparison.json", "application/json")
st.caption("Imported results are not independently verified. CSV execution, risk states and persistent holdout locking are not implemented in this viewer.")
