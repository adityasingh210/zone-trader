"""Interactive HTML chart: Weekly on top, Daily below, live zones from every TF drawn."""
import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots

from .indicators import ema

FILL = {  # (kind, role) -> fill ; role 0 = entry TF, 1 = mid, 2 = high
    ("demand", 2): "rgba(0,100,0,0.28)", ("demand", 1): "rgba(34,160,70,0.22)", ("demand", 0): "rgba(80,200,120,0.25)",
    ("supply", 2): "rgba(139,0,0,0.28)", ("supply", 1): "rgba(210,50,50,0.22)", ("supply", 0): "rgba(240,110,110,0.25)",
}


def _candles(fig, df, row, name):
    fig.add_trace(go.Candlestick(x=df.index, open=df.Open, high=df.High, low=df.Low, close=df.Close,
                                 name=name, showlegend=False), row=row, col=1)
    for n, col in ((20, "#1f77b4"), (50, "#ff7f0e")):
        fig.add_trace(go.Scatter(x=df.index, y=ema(df.Close, n), name=f"EMA{n}", line=dict(width=1, color=col),
                                 showlegend=(row == 2)), row=row, col=1)


def _zones(fig, zones, view: pd.DataFrame, row, t, pad_frac, roles):
    x_end = view.index[-1]
    lo, hi = view.Low.min(), view.High.max()
    pad = (hi - lo) * pad_frac
    for z in zones:
        if z.high < lo - pad or z.low > hi + pad:
            continue
        x0 = max(z.start, view.index[0])
        fresh = " fresh" if z.touches_before(t) == 0 else f" {z.touches_before(t)}x tested"
        fig.add_shape(type="rect", x0=x0, x1=x_end, y0=z.low, y1=z.high, line_width=0,
                      fillcolor=FILL[(z.kind, roles[z.tf])], layer="below", row=row, col=1)
        fig.add_annotation(x=x0, y=z.high, text=f"{z.tf} {z.pattern}{fresh}", showarrow=False,
                           font=dict(size=9), xanchor="left", yanchor="bottom", row=row, col=1)


def make_chart(mkt, dec: dict, path):
    cfg = mkt.cfg
    t = mkt.next_day
    low, mid, high = cfg.tfs
    roles = {low: 0, mid: 1, high: 2}
    names = cfg.tf_names
    d = mkt.tfs[low].iloc[-(300 if cfg.intraday else 250):]
    w = mkt.tfs[mid].iloc[-(250 if cfg.intraday else 156):]
    tr = dec["trends"]
    fig = make_subplots(rows=2, cols=1, row_heights=[0.45, 0.55], vertical_spacing=0.07,
                        subplot_titles=(f"{names[mid]}  (trend {tr[mid]}, {names[high]} {tr[high]})",
                                        f"{names[low]}  (trend {tr[low]})"))
    _candles(fig, w, 1, names[mid])
    _candles(fig, d, 2, names[low])
    _zones(fig, mkt.zones_at(t, tfs=(high, mid)), w, 1, t, 0.2, roles)
    _zones(fig, mkt.zones_at(t), d, 2, t, 0.1, roles)

    p = dec["plan"]
    if p:
        for y, label, col in ((p["entry"], "ENTRY", "#0a7d32"), (p["stop_loss"], "SL", "#c62828"),
                              (p["target"], "TARGET", "#1565c0")):
            fig.add_hline(y=y, line=dict(color=col, dash="dash", width=1.4), row=2, col=1,
                          annotation_text=f"{label} {y:,.2f}", annotation_position="right")

    title = f"{mkt.ticker}  |  Close {dec['price']:,.2f}  |  {dec['signal']}"
    if p:
        prob = f", win prob {p['probability']:.0%}" if p["probability"] is not None else ""
        title += f"  |  entry {p['entry']:,.2f}  SL {p['stop_loss']:,.2f}  T {p['target']:,.2f}  (R:R {p['rr']}{prob})"
    fig.update_layout(title=title, height=950, template="plotly_white", margin=dict(l=40, r=110, t=80, b=30),
                      legend=dict(orientation="h", y=1.04, x=1, xanchor="right"))
    fig.update_xaxes(rangeslider_visible=False)
    breaks = [dict(bounds=["sat", "mon"])]
    if cfg.intraday:
        breaks.append(dict(bounds=[15.5, 9.25], pattern="hour"))
        fig.update_xaxes(rangebreaks=breaks, row=1, col=1)
    fig.update_xaxes(rangebreaks=breaks, row=2, col=1)
    fig.write_html(str(path), include_plotlyjs="cdn", encoding="utf-8")


def equity_chart(trades: pd.DataFrame, path=None):
    fig = go.Figure()
    for side, col in (("LONG", "#0a7d32"), ("SHORT", "#c62828")):
        t = trades[(trades["side"] == side) & trades["passes_rules"]].sort_values("exit_date")
        if len(t):
            fig.add_trace(go.Scatter(x=t["exit_date"], y=t["r"].cumsum(), name=f"{side} (rules passed)",
                                     line=dict(color=col)))
    fig.update_layout(title="Backtest: cumulative profit in R (1R = risk per trade)", template="plotly_white",
                      yaxis_title="Total R", height=500)
    if path:
        fig.write_html(str(path), include_plotlyjs="cdn", encoding="utf-8")
    return fig


def advanced_fig(mkt, dec, pos=None, bars=None):
    """Price + zones + EMA 20/50/200 + plan lines, then Volume, RSI(14) and Delivery % panels."""
    from .indicators import rsi

    cfg = mkt.cfg
    low, mid, high = cfg.tfs
    roles = {low: 0, mid: 1, high: 2}
    full = mkt.tfs[low]
    d = full.iloc[-(bars or (300 if cfg.intraday else 220)):]
    has_dlv = "Delivery" in d.columns and d["Delivery"].notna().any() and (d["Delivery"] > 0).any()
    rows = 4 if has_dlv else 3
    heights = [0.58, 0.14, 0.14, 0.14][:rows]
    titles = ["Price + zones", "Volume", "RSI (14)", "Delivery %"][:rows]
    fig = make_subplots(rows=rows, cols=1, shared_xaxes=True, row_heights=heights, vertical_spacing=0.03,
                        subplot_titles=titles)
    fig.add_trace(go.Candlestick(x=d.index, open=d.Open, high=d.High, low=d.Low, close=d.Close,
                                 name=cfg.tf_names[low], showlegend=False), row=1, col=1)
    for n, col in ((20, "#1f77b4"), (50, "#ff7f0e"), (200, "#7b1fa2")):
        fig.add_trace(go.Scatter(x=d.index, y=ema(full.Close, n).loc[d.index], name=f"EMA{n}",
                                 line=dict(width=1.2, color=col)), row=1, col=1)
    _zones(fig, mkt.zones_at(mkt.next_day), d, 1, mkt.next_day, 0.12, roles)

    p = pos or dec.get("plan")
    if p:
        for y, label, col in ((p["entry"], "ENTRY", "#0a7d32"), (p["stop_loss"], "SL", "#c62828"),
                              (p["target"], "TARGET", "#1565c0")):
            fig.add_hline(y=y, line=dict(color=col, dash="dash", width=1.5), row=1, col=1,
                          annotation_text=f"{label} {y:,.2f}", annotation_position="right")
    if dec.get("live_price"):
        fig.add_hline(y=dec["live_price"], line=dict(color="#000", dash="dot", width=1), row=1, col=1,
                      annotation_text=f"LIVE {dec['live_price']:,.2f}", annotation_position="left")

    colors = ["#2e7d32" if c >= o else "#c62828" for o, c in zip(d.Open, d.Close)]
    fig.add_trace(go.Bar(x=d.index, y=d.Volume, marker_color=colors, name="Volume", showlegend=False), row=2, col=1)
    fig.add_trace(go.Scatter(x=d.index, y=d.Volume.rolling(20).mean(), name="Vol avg 20",
                             line=dict(width=1, color="#555"), showlegend=False), row=2, col=1)
    r = rsi(full.Close).loc[d.index]
    fig.add_trace(go.Scatter(x=d.index, y=r, name="RSI", line=dict(width=1.2, color="#6a1b9a"), showlegend=False),
                  row=3, col=1)
    for lvl in (30, 70):
        fig.add_hline(y=lvl, line=dict(color="#999", dash="dot", width=1), row=3, col=1)
    if has_dlv:
        dp = (d["Delivery"] / d["Volume"].replace(0, float("nan")) * 100)
        fig.add_trace(go.Bar(x=d.index, y=dp, name="Delivery %", marker_color="#00897b", showlegend=False),
                      row=4, col=1)

    breaks = [dict(bounds=["sat", "mon"])]
    if cfg.intraday:
        breaks.append(dict(bounds=[15.5, 9.25], pattern="hour"))
    fig.update_xaxes(rangeslider_visible=False, rangebreaks=breaks)
    fig.update_layout(height=820, template="plotly_white", margin=dict(l=10, r=90, t=40, b=10),
                      legend=dict(orientation="h", y=1.04, x=0), hovermode="x unified")
    return fig


def weekly_fig(mkt, dec):
    """Bigger-picture chart (mid timeframe) with its zones."""
    cfg = mkt.cfg
    low, mid, high = cfg.tfs
    w = mkt.tfs[mid].iloc[-(250 if cfg.intraday else 156):]
    fig = go.Figure()
    fig.add_trace(go.Candlestick(x=w.index, open=w.Open, high=w.High, low=w.Low, close=w.Close, showlegend=False))
    for n, col in ((20, "#1f77b4"), (50, "#ff7f0e")):
        fig.add_trace(go.Scatter(x=w.index, y=ema(mkt.tfs[mid].Close, n).loc[w.index], name=f"EMA{n}",
                                 line=dict(width=1, color=col)))
    roles = {low: 0, mid: 1, high: 2}
    for z in mkt.zones_at(mkt.next_day, tfs=(high, mid)):
        lo_, hi_ = w.Low.min(), w.High.max()
        if z.high < lo_ * 0.8 or z.low > hi_ * 1.2:
            continue
        fig.add_shape(type="rect", x0=max(z.start, w.index[0]), x1=w.index[-1], y0=z.low, y1=z.high,
                      line_width=0, fillcolor=FILL[(z.kind, roles[z.tf])], layer="below")
    fig.update_xaxes(rangeslider_visible=False)
    fig.update_layout(height=420, template="plotly_white", margin=dict(l=10, r=10, t=30, b=10),
                      title=f"{cfg.tf_names[mid]} chart — trend {dec['trends'][mid]}, {cfg.tf_names[high]} {dec['trends'][high]}")
    return fig
