"""Grafik Plotly. Aturan: satu sumbu (tanpa dual-axis), garis/batang tipis, grid hairline netral,
warna kategorikal berurutan tetap, label langsung di ujung garis, status memakai warna + teks."""
import plotly.graph_objects as go

import theme


def _reset_button(fig, mode):
    """Tombol di kanan atas grafik: kembalikan kedua sumbu ke rentang awal (di sisi browser, tanpa rerun)."""
    fig.update_layout(updatemenus=[dict(
        type="buttons", showactive=False, x=1, xanchor="right", y=1, yanchor="bottom",
        pad=dict(t=0, r=0, b=8, l=0), bgcolor="rgba(0,0,0,0)", bordercolor=theme.AXIS[mode], borderwidth=1,
        font=dict(size=12, color=theme.INK2[mode]),
        buttons=[dict(label="Reset zoom", method="relayout",
                      args=[{"xaxis.autorange": True, "yaxis.autorange": True}])],
    )])


def _base(fig, mode, height=360, legend=False, hover="closest", right_margin=8):
    fig.update_layout(
        height=height, margin=dict(l=8, r=right_margin, t=48, b=8),
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
        font=dict(size=13), hovermode=hover, showlegend=legend,
        legend=dict(orientation="h", yanchor="bottom", y=1.02, x=0),
    )
    fig.update_xaxes(showgrid=False, linecolor=theme.AXIS[mode], ticks="", zeroline=False)
    fig.update_yaxes(gridcolor=theme.GRID, zeroline=False, ticks="", linecolor="rgba(0,0,0,0)")
    _reset_button(fig, mode)
    return fig


def _target_line(fig, mode, y=None, x=None, text=""):
    ink = theme.INK2[mode]
    if y is not None:
        fig.add_hline(y=y, line_width=1, line_dash="dash", line_color=ink,
                      annotation_text=text, annotation_position="top left", annotation_font=dict(size=12, color=ink))
    if x is not None:
        fig.add_vline(x=x, line_width=1, line_dash="dash", line_color=ink,
                      annotation_text=text, annotation_position="top right", annotation_font=dict(size=12, color=ink))


def _spread(values, min_gap):
    """Geser posisi label yang terlalu rapat agar tidak bertabrakan (urutan tetap)."""
    order = sorted(range(len(values)), key=lambda i: values[i])
    pos = list(values)
    for a, b in zip(order, order[1:]):
        if pos[b] - pos[a] < min_gap:
            pos[b] = pos[a] + min_gap
    return pos


def line_chart(df, x, series, mode, yfmt=".1f", ysuffix="", target=None, target_text="", height=340):
    """series: daftar (kolom, nama). Warna = slot kategorikal berurutan. >= 2 seri: legenda + label langsung."""
    fig = go.Figure()
    colors = theme.SERIES[mode]
    ends = []
    for i, (col, name) in enumerate(series):
        d = df[[x, col]].dropna()
        fig.add_trace(go.Scatter(
            x=d[x], y=d[col], mode="lines", name=name, line=dict(width=2, color=colors[i]),
            hovertemplate=f"{name}: %{{y:,{yfmt}}}{ysuffix}<extra></extra>"))
        if len(d):
            ends.append((name, d[x].iloc[-1], float(d[col].iloc[-1]), colors[i]))
    multi = len(series) >= 2
    if multi and ends:
        lo, hi = min(e[2] for e in ends), max(e[2] for e in ends)
        span = (hi - lo) or abs(hi) or 1.0
        ys = _spread([e[2] for e in ends], span * 0.09)
        for (name, xv, yv, c), ypos in zip(ends, ys):
            fig.add_annotation(x=xv, y=ypos, text=name, showarrow=False, xanchor="left", xshift=8,
                               font=dict(size=12))
    if target is not None:
        _target_line(fig, mode, y=target, text=target_text)
    _base(fig, mode, height=height, legend=multi, hover="x unified", right_margin=110 if multi else 8)
    fig.update_yaxes(ticksuffix=ysuffix)
    return fig


def column_chart(df, x, y, mode, ok_mask=None, ok_label="Sesuai target", bad_label="Di luar target",
                 yfmt=".1f", ysuffix="", target=None, target_text="", height=360, hover_cols=None):
    """Satu seri = satu warna (slot 1). Bila ok_mask diberikan: batang di luar target memakai warna status 'bad'
    dan legenda dua entri (warna tidak berdiri sendiri: ada teks)."""
    fig = go.Figure()
    blue = theme.SERIES[mode][0]
    custom = df[hover_cols].values if hover_cols else None
    ht = f"%{{x}}<br>%{{y:,{yfmt}}}{ysuffix}"
    if hover_cols:
        ht += "<br>%{customdata[0]}"
    ht += "<extra></extra>"
    if ok_mask is None:
        fig.add_trace(go.Bar(x=df[x], y=df[y], marker_color=blue, customdata=custom, hovertemplate=ht, name=y))
        legend = False
    else:
        for mask, color, name in ((ok_mask, blue, ok_label), (~ok_mask, theme.STATUS["bad"], bad_label)):
            d = df[mask]
            fig.add_trace(go.Bar(x=d[x], y=d[y], marker_color=color, name=name,
                                 customdata=d[hover_cols].values if hover_cols else None, hovertemplate=ht))
        legend = True
    if target is not None:
        _target_line(fig, mode, y=target, text=target_text)
    _base(fig, mode, height=height, legend=legend)
    fig.update_layout(bargap=0.35, barmode="overlay")
    fig.update_yaxes(ticksuffix=ysuffix)
    fig.update_xaxes(type="category", tickangle=-60 if len(df) > 14 else 0)
    return fig


def bar_chart_h(df, value, label, mode, xfmt=".1f", xsuffix="", ok_mask=None, ok_label="Sesuai target",
                bad_label="Di luar target", target=None, target_text="", height=None):
    """Batang horizontal berurut (terbesar di atas)."""
    d = df.iloc[::-1]                      # plotly menggambar dari bawah
    fig = go.Figure()
    blue = theme.SERIES[mode][0]
    ht = f"%{{y}}<br>%{{x:,{xfmt}}}{xsuffix}<extra></extra>"
    if ok_mask is None:
        fig.add_trace(go.Bar(x=d[value], y=d[label], orientation="h", marker_color=blue, hovertemplate=ht))
        legend = False
    else:
        m = ok_mask.iloc[::-1]
        for mask, color, name in ((m, blue, ok_label), (~m, theme.STATUS["bad"], bad_label)):
            dd = d[mask]
            fig.add_trace(go.Bar(x=dd[value], y=dd[label], orientation="h", marker_color=color, name=name,
                                 hovertemplate=ht))
        legend = True
    if target is not None:
        _target_line(fig, mode, x=target, text=target_text)
    h = height or max(260, 26 * len(d) + 70)
    _base(fig, mode, height=h, legend=legend)
    fig.update_layout(bargap=0.4, barmode="overlay")
    fig.update_xaxes(showgrid=True, gridcolor=theme.GRID, ticksuffix=xsuffix)
    fig.update_yaxes(showgrid=False, type="category", automargin=True)
    return fig


def scatter_chart(df, x, y, mode, hover, xtitle="", ytitle="", height=360):
    """Satu warna (slot 1). Hover memuat nama titik."""
    fig = go.Figure(go.Scatter(
        x=df[x], y=df[y], mode="markers", text=df[hover],
        marker=dict(size=10, color=theme.SERIES[mode][0], line=dict(width=2, color="rgba(0,0,0,0)")),
        hovertemplate="%{text}<br>" + xtitle + ": %{x:,.1f}<br>" + ytitle + ": %{y:,.0f}<extra></extra>"))
    _base(fig, mode, height=height)
    fig.update_xaxes(title=xtitle, showgrid=True, gridcolor=theme.GRID)
    fig.update_yaxes(title=ytitle)
    return fig
