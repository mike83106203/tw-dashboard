"""台股盤後儀表板：大盤融資維持率(估算)、富台指(日K+KD)、美元兌台幣(日K+KD)、黃金期貨(日K+KD)、CNN 恐懼與貪婪指數、三大法人買賣超"""
import os, time, datetime as dt
import requests, pandas as pd, streamlit as st, plotly.graph_objects as go
from plotly.subplots import make_subplots

st.set_page_config(page_title="台股盤後儀表板", layout="wide")

# 自訂黑色外框樣式 + 台股習慣紅漲綠跌（metric）
st.markdown("""
<style>
[data-testid="stVerticalBlockBorderWrapper"] {
    border: 1.5px solid #111111 !important;
    border-radius: 10px !important;
    padding: 6px 12px 10px 12px !important;
    box-shadow: 0 2px 6px rgba(0, 0, 0, 0.06) !important;
}
[data-testid="stMetricDelta"] svg[data-testid="stMetricDeltaIcon-Up"],
[data-testid="stMetricDelta"] svg[data-testid="stMetricDeltaIcon-Up"] + div {
    color: #d92b2b !important;
    fill: #d92b2b !important;
}
[data-testid="stMetricDelta"] svg[data-testid="stMetricDeltaIcon-Down"],
[data-testid="stMetricDelta"] svg[data-testid="stMetricDeltaIcon-Down"] + div {
    color: #16a34a !important;
    fill: #16a34a !important;
}
</style>
""", unsafe_allow_html=True)

RED = "#d92b2b"    # 台股漲 / 買超：紅
GREEN = "#16a34a"  # 台股跌 / 賣超：綠

BASE = os.path.dirname(os.path.abspath(__file__))
INST_CSV, MARGIN_CSV = os.path.join(BASE, "institutional.csv"), os.path.join(BASE, "margin.csv")
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0 Safari/537.36")
TW = dt.timezone(dt.timedelta(hours=8))

def num(s):
    try: return float(str(s).replace(",", ""))
    except Exception: return None

def add_kd(df, n=9):
    """計算台股常用 KD(9, 3, 3) 指標"""
    df = df.copy()
    low_n = df["low"].rolling(window=n, min_periods=1).min()
    high_n = df["high"].rolling(window=n, min_periods=1).max()
    denom = (high_n - low_n).replace(0, pd.NA)
    rsv = ((df["close"] - low_n) / denom * 100).fillna(50.0)
    k_list, d_list = [], []
    k, d = 50.0, 50.0
    for val in rsv:
        k = (2 / 3) * k + (1 / 3) * float(val)
        d = (2 / 3) * d + (1 / 3) * k
        k_list.append(round(k, 2))
        d_list.append(round(d, 2))
    df["K"] = k_list
    df["D"] = d_list
    return df

def make_k_kd_fig(x, df, name, prev_close=None, height=420):
    """建立 K 線（上）+ KD 指標（下）雙子圖，台股紅漲綠跌"""
    fig = make_subplots(
        rows=2, cols=1, shared_xaxes=True, vertical_spacing=0.06,
        row_heights=[0.68, 0.32]
    )
    fig.add_trace(go.Candlestick(
        x=x, open=df["open"], high=df["high"], low=df["low"], close=df["close"],
        name=name,
        increasing=dict(line=dict(color=RED), fillcolor=RED),
        decreasing=dict(line=dict(color=GREEN), fillcolor=GREEN),
    ), row=1, col=1)
    if prev_close is not None:
        fig.add_hline(y=prev_close, line_dash="dot", line_color="gray",
                      annotation_text=f"昨收 {prev_close:,.2f}", row=1, col=1)

    fig.add_trace(go.Scatter(x=x, y=df["K"], mode="lines", name="K(9)",
                             line=dict(color="#1f77b4", width=1.6)), row=2, col=1)
    fig.add_trace(go.Scatter(x=x, y=df["D"], mode="lines", name="D(9)",
                             line=dict(color="#ff7f0e", width=1.6)), row=2, col=1)
    fig.add_hline(y=80, line_dash="dot", line_color="red", row=2, col=1)
    fig.add_hline(y=20, line_dash="dot", line_color="green", row=2, col=1)

    fig.update_yaxes(title_text="價格", row=1, col=1)
    fig.update_yaxes(title_text="KD", range=[0, 100], row=2, col=1)
    fig.update_layout(
        height=height, margin=dict(t=20, b=20),
        xaxis_rangeslider_visible=False,
        xaxis2_rangeslider_visible=False,
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1)
    )
    return fig

def twse(url):
    """證交所有頻率限制，每次請求間隔 5 秒，被擋時等待重試"""
    for _ in range(4):
        time.sleep(5)
        try: return requests.get(url, headers={"User-Agent": UA}, timeout=30).json()
        except Exception: time.sleep(30)
    raise RuntimeError("證交所暫時拒絕連線，請稍後再更新")

def recent_days(n):
    d, out = dt.datetime.now(TW).date(), []
    while len(out) < n:
        if d.weekday() < 5: out.append(d.strftime("%Y%m%d"))
        d -= dt.timedelta(days=1)
    return out

def load(path):
    return pd.read_csv(path, dtype={"date": str}) if os.path.exists(path) else pd.DataFrame()

# ---------- Yahoo Finance（美元兌台幣、黃金期貨 日 K OHLC） ----------
@st.cache_data(ttl=30)
def fetch_yahoo(symbol, range_="3mo", interval="1d"):
    """透過 Yahoo Finance Chart API 抓取報價與日 K OHLC 資料"""
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol}?range={range_}&interval={interval}"
    r = requests.get(url, headers={"User-Agent": UA}, timeout=15)
    r.raise_for_status()
    res = r.json()["chart"]["result"][0]
    meta = res["meta"]
    ts = res.get("timestamp", [])
    q = res["indicators"]["quote"][0]
    df = pd.DataFrame({
        "time": pd.to_datetime(ts, unit="s", utc=True),
        "open": q.get("open", []),
        "high": q.get("high", []),
        "low": q.get("low", []),
        "close": q.get("close", []),
    }).dropna(subset=["time", "open", "high", "low", "close"])
    df["time"] = df["time"].dt.tz_convert(TW).dt.tz_localize(None).dt.strftime("%Y-%m-%d")
    df = df.drop_duplicates(subset=["time"], keep="last").sort_values("time").reset_index(drop=True)
    return meta, add_kd(df)

# ---------- 三大法人 ----------
def fetch_inst(d):
    j = twse(f"https://www.twse.com.tw/rwd/zh/fund/BFI82U?response=json&dayDate={d}&type=day")
    if j.get("stat") != "OK" or j.get("date") not in (None, d): return None
    r = {row[0]: num(row[3]) / 1e8 for row in j["data"]}
    g = lambda k: sum(v for n, v in r.items() if n.startswith(k))
    return {"date": d, "foreign": round(g("外資"), 2), "trust": round(g("投信"), 2),
            "dealer": round(g("自營商"), 2), "total": round(r.get("合計", 0), 2)}

# ---------- 融資維持率（估算） ----------
def fetch_margin(d):
    """維持率 ≈ Σ(各股融資餘額張數×1000×收盤價) ÷ 融資金額；集中市場"""
    m = twse(f"https://www.twse.com.tw/rwd/zh/marginTrading/MI_MARGN?response=json&selectType=ALL&date={d}")
    if m.get("stat") != "OK" or m.get("date") != d: return None
    total_amt = num(m["tables"][0]["data"][2][5]) * 1000
    p = twse(f"https://www.twse.com.tw/exchangeReport/MI_INDEX?response=json&type=ALLBUT0999&date={d}")
    if p.get("date") not in (None, d): return None
    px = {}
    for t in p.get("tables", []):
        f = t.get("fields", [])
        if "證券代號" in f and "收盤價" in f:
            i, c = f.index("證券代號"), f.index("收盤價")
            px.update({r[i]: num(r[c]) for r in t["data"] if num(r[c])})
    if not px: return None
    mv = sum((num(r[6]) or 0) * 1000 * px[r[0]] for r in m["tables"][1]["data"] if r[0] in px)
    return {"date": d, "est": round(mv / total_amt * 100, 2),
            "margin_amt_100m": round(total_amt / 1e8, 1)}

def update_csv(path, fetcher, days):
    df = load(path); have = set(df["date"]) if not df.empty else set()
    new, today = [], dt.datetime.now(TW).strftime("%Y%m%d")
    for d in days:
        if d in have and d != today: continue
        try:
            row = fetcher(d)
            if row: new.append(row)
        except Exception as e:
            st.toast(f"{d} 抓取失敗：{e}")
            break
    if new:
        df = pd.concat([df[~df["date"].isin([r["date"] for r in new])] if not df.empty else df,
                        pd.DataFrame(new)]).sort_values("date")
        df.to_csv(path, index=False)
    elif not df.empty:
        df = df.sort_values("date")
    return df

# ---------- 富台指（SGX FTSE Taiwan Index Futures） ----------
SGX = "https://api.sgx.com/derivatives/v1.0"
SGX_H = {"User-Agent": UA, "Origin": "https://www.sgx.com", "Referer": "https://www.sgx.com/"}

@st.cache_data(ttl=300)
def fetch_ftw():
    """回傳近月合約的日盤、夜盤報價與近 3 個月日 K 線 + KD 指標"""
    q = "order=asc&orderby=delivery-month&category=futures&t=1&showTonsContract=N"
    get = lambda s: requests.get(f"{SGX}/contract-code/TWN?{q}&session={s}",
                                 headers=SGX_H, timeout=20).json()["data"]
    day = [r for r in get(0) if r.get("it") == "twnfc"]
    if not day: raise RuntimeError("SGX 沒有回傳富台指合約")
    near = max(day, key=lambda r: r.get("open-interest") or 0)
    sym = near["symbol"]
    night = next((r for r in get(1) if r["symbol"] == sym), None)

    def norm_date(d):
        s = str(d).replace("-", "").strip()[:8]
        return f"{s[:4]}-{s[4:6]}-{s[6:8]}" if len(s) == 8 else str(d)

    h = requests.get(f"{SGX}/history/symbol/{sym}?days=3m&category=futures",
                     headers=SGX_H, timeout=20).json()["data"]
    rows = []
    for r in h:
        c = num(r.get("daily-settlement-price"))
        o = num(r.get("open-price")) or c
        hi = num(r.get("high-price"))
        lo = num(r.get("low-price"))
        rows.append({"date": norm_date(r.get("base-date")), "open": o, "high": hi, "low": lo, "close": c})

    if near.get("daily-settlement-price-adj") is not None and near.get("base-date"):
        c_adj = num(near["daily-settlement-price-adj"])
        o_adj = num(near.get("open-price-adj")) or num(near.get("open-price")) or c_adj
        hi_adj = num(near.get("session-traded-high-adj"))
        lo_adj = num(near.get("session-traded-low-adj"))
        rows.append({"date": norm_date(near["base-date"]), "open": o_adj, "high": hi_adj, "low": lo_adj, "close": c_adj})

    hist = pd.DataFrame(rows).dropna(subset=["date", "close"])
    hist = hist.drop_duplicates(subset=["date"], keep="last").sort_values("date").reset_index(drop=True)
    if not hist.empty:
        prev_c = hist["close"].shift(1).fillna(hist["open"])
        hist["open"] = hist["open"].fillna(prev_c)
        hist["high"] = hist["high"].fillna(hist[["open", "close"]].max(axis=1))
        hist["low"] = hist["low"].fillna(hist[["open", "close"]].min(axis=1))
        hist = add_kd(hist)
    return near, night, hist

# ---------- CNN ----------
@st.cache_data(ttl=30)
def fetch_cnn():
    h = {"User-Agent": UA, "Accept": "application/json, text/plain, */*",
         "Referer": "https://edition.cnn.com/", "Origin": "https://edition.cnn.com"}
    j = requests.get("https://production.dataviz.cnn.io/index/fearandgreed/graphdata",
                     headers=h, timeout=20)
    j.raise_for_status(); j = j.json()
    fg = j["fear_and_greed"]
    hist = pd.DataFrame(j["fear_and_greed_historical"]["data"])
    hist["date"] = pd.to_datetime(hist["x"], unit="ms")
    return fg, hist

@st.cache_data(ttl=300)
def refresh_twse():
    inst = update_csv(INST_CSV, fetch_inst, recent_days(15)[::-1])
    mar = update_csv(MARGIN_CSV, fetch_margin, recent_days(10))
    return inst, mar

# ---------- 畫面（1x1 單欄垂直排版） ----------
c1, c2, c3 = st.columns([4, 1.5, 1])
c1.title("台股盤後儀表板")
auto_refresh = c2.toggle("每 30 秒自動更新", value=True)
if c3.button("立即更新"):
    st.cache_data.clear()

with st.spinner("抓取證交所資料中（首次約需 2 分鐘）…"):
    inst, mar = refresh_twse()

st.caption(f"更新時間：{dt.datetime.now(TW):%Y-%m-%d %H:%M:%S}（台北）｜每 30 秒自動重新整理：{'開啟' if auto_refresh else '關閉'}")
fmt = lambda d: f"{d[:4]}/{d[4:6]}/{d[6:]}"

# 1. 大盤融資維持率
with st.container(border=True):
    st.subheader("大盤融資維持率（集中市場估算）")
    if not mar.empty:
        last = mar.iloc[-1]; prev = mar.iloc[-2] if len(mar) > 1 else last
        a, c = st.columns(2)
        a.metric(f"維持率估算（{fmt(last.date)}）", f"{last.est:.2f}%", f"{last.est - prev.est:+.2f}")
        c.metric("融資餘額", f"{last.margin_amt_100m:,.0f} 億")
        fig = go.Figure()
        x = [fmt(d) for d in mar.date]
        fig.add_scatter(x=x, y=mar.est, name="維持率", mode="lines+markers", line=dict(color=RED))
        fig.add_hline(y=120, line_dash="dash", line_color="gray", annotation_text="120% 觀察線")
        fig.update_layout(height=300, margin=dict(t=20, b=20))
        st.plotly_chart(fig, use_container_width=True)
        st.caption("算法：各股融資餘額×收盤價 ÷ 融資金額。屬估算，與證交所或媒體公布值會有差距。")
    else:
        st.warning("融資資料抓取失敗，請稍後按「立即更新」。")

# 2. 富台指（日 K 圖 + KD 指標）
with st.container(border=True):
    st.subheader("富台指（SGX 富時台灣指數期貨｜日 K + KD）")
    try:
        near, night, fh = fetch_ftw()
        base = near.get("daily-settlement-price-adj") or near.get("last-traded-price-adj")
        a, b, c, d = st.columns(4)
        a.metric(f"日盤 {near['symbol']}（{fmt(str(near['base-date']).replace('-', ''))}）",
                 f"{near['last-traded-price-adj']:,.2f}",
                 f"{near['change-adj']:+.2f}（{near['change-percentage']:+.2f}%）" if near.get("change-adj") is not None else None)
        if night and night.get("last-traded-price-adj"):
            n = night["last-traded-price-adj"]; chg = n - base
            b.metric(f"夜盤（更新 {night['last-update-time'][5:16]}）", f"{n:,.2f}",
                     f"{chg:+.2f}（{chg / base * 100:+.2f}%）")
        else:
            b.metric("夜盤", "尚無成交")
        c.metric("日盤高 / 低", f"{near['session-traded-high-adj']:,.0f} / {near['session-traded-low-adj']:,.0f}")
        d.metric("未平倉量", f"{near['open-interest']:,.0f} 口")
        if not fh.empty:
            f4 = make_k_kd_fig(fh["date"], fh, "富台指日K", height=420)
            f4.update_xaxes(type="category", row=1, col=1)
            f4.update_xaxes(type="category", row=2, col=1)
            st.plotly_chart(f4, use_container_width=True)
            st.caption(f"最新 KD(9,3,3)：K = {fh['K'].iloc[-1]:.2f}｜D = {fh['D'].iloc[-1]:.2f}｜K 線依台股習慣紅漲綠跌。")
    except Exception as e:
        st.warning(f"富台指資料抓取失敗：{e}")

# 3. 美元兌台幣（日 K 圖 + KD 指標）
with st.container(border=True):
    st.subheader("美元兌台幣（USD/TWD｜日 K + KD）")
    try:
        m_fx, df_fx = fetch_yahoo("TWD=X", range_="3mo", interval="1d")
        px = m_fx.get("regularMarketPrice") or df_fx["close"].iloc[-1]
        prev_c = df_fx["close"].iloc[-2] if len(df_fx) > 1 else (m_fx.get("previousClose") or px)
        chg = px - prev_c
        m1, m2 = st.columns(2)
        m1.metric("最新報價", f"{px:.3f}", f"{chg:+.3f}（{chg / prev_c * 100:+.2f}%）")
        if m_fx.get("regularMarketDayHigh") and m_fx.get("regularMarketDayLow"):
            m2.metric("當日高 / 低", f"{m_fx['regularMarketDayHigh']:.3f} / {m_fx['regularMarketDayLow']:.3f}")
        f_fx = make_k_kd_fig(df_fx["time"], df_fx, "USD/TWD 日K", height=420)
        f_fx.update_xaxes(type="category", row=1, col=1)
        f_fx.update_xaxes(type="category", row=2, col=1)
        st.plotly_chart(f_fx, use_container_width=True)
        st.caption(f"最新 KD(9,3,3)：K = {df_fx['K'].iloc[-1]:.2f}｜D = {df_fx['D'].iloc[-1]:.2f}｜資料來源：Yahoo Finance（TWD=X，近 3 個月日 K，每 30 秒自動更新）。")
    except Exception as e:
        st.warning(f"美元兌台幣抓取失敗：{e}")

# 4. 黃金期貨（日 K 圖 + KD 指標）
with st.container(border=True):
    st.subheader("黃金期貨走勢（COMEX GC=F｜日 K + KD）")
    try:
        m_au, df_au = fetch_yahoo("GC=F", range_="3mo", interval="1d")
        px = m_au.get("regularMarketPrice") or df_au["close"].iloc[-1]
        prev_c = df_au["close"].iloc[-2] if len(df_au) > 1 else (m_au.get("previousClose") or px)
        chg = px - prev_c
        m1, m2 = st.columns(2)
        m1.metric("最新價格（USD/oz）", f"{px:,.2f}", f"{chg:+.2f}（{chg / prev_c * 100:+.2f}%）")
        if m_au.get("regularMarketDayHigh") and m_au.get("regularMarketDayLow"):
            m2.metric("當日高 / 低", f"{m_au['regularMarketDayHigh']:,.1f} / {m_au['regularMarketDayLow']:,.1f}")
        f_au = make_k_kd_fig(df_au["time"], df_au, "黃金期貨日K", height=420)
        f_au.update_xaxes(type="category", row=1, col=1)
        f_au.update_xaxes(type="category", row=2, col=1)
        st.plotly_chart(f_au, use_container_width=True)
        st.caption(f"最新 KD(9,3,3)：K = {df_au['K'].iloc[-1]:.2f}｜D = {df_au['D'].iloc[-1]:.2f}｜資料來源：Yahoo Finance（GC=F，近 3 個月日 K，每 30 秒自動更新）。")
    except Exception as e:
        st.warning(f"黃金期貨抓取失敗：{e}")

# 5. CNN 恐懼與貪婪指數
with st.container(border=True):
    st.subheader("CNN 恐懼與貪婪指數")
    try:
        fg, hist = fetch_cnn()
        score = fg["score"]
        l, r = st.columns([1, 2])
        g = go.Figure(go.Indicator(mode="gauge+number", value=score,
            title={"text": fg["rating"].title()},
            gauge={"axis": {"range": [0, 100]}, "bar": {"color": "black"},
                   "steps": [{"range": [0, 25], "color": "#d73027"}, {"range": [25, 45], "color": "#fc8d59"},
                             {"range": [45, 55], "color": "#ffffbf"}, {"range": [55, 75], "color": "#91cf60"},
                             {"range": [75, 100], "color": "#1a9850"}]}))
        g.update_layout(height=260, margin=dict(t=40, b=0))
        l.plotly_chart(g, use_container_width=True)
        l.caption(f"前一日 {fg['previous_close']:.0f}｜一週前 {fg['previous_1_week']:.0f}｜一月前 {fg['previous_1_month']:.0f}")
        h = hist.tail(60)
        f2 = go.Figure(go.Scatter(x=h.date, y=h.y, mode="lines"))
        f2.add_hline(y=50, line_dash="dot")
        f2.update_layout(height=260, margin=dict(t=20, b=0), yaxis_range=[0, 100])
        r.plotly_chart(f2, use_container_width=True)
    except Exception as e:
        st.warning(f"CNN 資料抓取失敗：{e}")

# 6. 三大法人買賣超（柱狀圖依身分分色，表格數字買紅賣綠）
with st.container(border=True):
    st.subheader("三大法人買賣超（集中市場，億元）")
    if not inst.empty:
        t = inst.tail(10); last = t.iloc[-1]
        cols = st.columns(4)
        for col, k, n in zip(cols, ["total", "foreign", "trust", "dealer"], ["合計", "外資", "投信", "自營商"]):
            col.metric(f"{n}（{fmt(last.date)}）", f"{last[k]:+,.2f}")
        x = [fmt(d) for d in t.date]
        f3 = go.Figure()
        for k, n, color in [
            ("foreign", "外資", "#1f77b4"),
            ("trust", "投信", "#ff7f0e"),
            ("dealer", "自營商", "#9467bd"),
        ]:
            f3.add_bar(x=x, y=t[k], name=n, marker_color=color)
        f3.add_scatter(x=x, y=t.total, name="合計", mode="lines+markers", line=dict(color="#7FE8E7", width=2))
        f3.add_hline(y=0, line_dash="solid", line_color="gray", line_width=1)
        f3.update_layout(barmode="group", height=340, margin=dict(t=20, b=20))
        st.plotly_chart(f3, use_container_width=True)

        disp = t.rename(columns={"date": "日期", "foreign": "外資", "trust": "投信",
                                 "dealer": "自營商", "total": "合計"}).copy()
        disp["日期"] = disp["日期"].apply(fmt)
        num_cols = ["外資", "投信", "自營商", "合計"]

        def color_buy_sell(val):
            if val > 0:
                return f"color: {RED}; font-weight: 600;"
            elif val < 0:
                return f"color: {GREEN}; font-weight: 600;"
            return ""

        styled_df = disp.style.map(color_buy_sell, subset=num_cols).format("{:+,.2f}", subset=num_cols)
        st.dataframe(styled_df, hide_index=True, use_container_width=True)
    else:
        st.warning("法人資料抓取失敗，請稍後按「立即更新」。")

# 每 30 秒整頁自動重新整理
if auto_refresh:
    time.sleep(30)
    st.rerun()
