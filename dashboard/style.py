"""Gaya visual: grainy gradient + aksen glass, navigasi sidebar bergaya website, identitas perusahaan."""
import base64
import os

HERE = os.path.dirname(os.path.abspath(__file__))
ASSETS = os.path.join(HERE, "assets")

COMPANY = "PT Batagor Banua Sejahtera"
TAGLINE = "Dari pasar hingga ke keranjang"

_GRAIN = ("<svg xmlns='http://www.w3.org/2000/svg' width='220' height='220'>"
          "<filter id='n'><feTurbulence type='fractalNoise' baseFrequency='0.85' numOctaves='3' stitchTiles='stitch'/>"
          "<feColorMatrix values='0 0 0 0 0.5  0 0 0 0 0.5  0 0 0 0 0.5  0 0 0 0.9 0'/></filter>"
          "<rect width='100%' height='100%' filter='url(#n)'/></svg>")
GRAIN_URI = "data:image/svg+xml;base64," + base64.b64encode(_GRAIN.encode()).decode()


def asset(name):
    return os.path.join(ASSETS, name)


def mark_svg_inline():
    with open(asset("mark.svg"), encoding="utf-8") as f:
        return f.read().replace('width="48" height="48"', 'width="40" height="40"')


_ICON_PATHS = {
    "calendar": '<rect x="3" y="4.5" width="18" height="16.5" rx="3"/><path d="M3 10h18M8 2.5v4M16 2.5v4"/>',
    "check": '<circle cx="12" cy="12" r="9"/><path d="m8 12.4 2.7 2.7L16 9.6"/>',
    "cross": '<circle cx="12" cy="12" r="9"/><path d="m9 9 6 6M15 9l-6 6"/>',
}


def icon(name):
    """Ikon garis SVG untuk HTML buatan sendiri; warnanya mengikuti teks (currentColor)."""
    return (f'<svg class="ico" xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="14" height="14" fill="none" '
            f'stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">{_ICON_PATHS[name]}</svg>')


def css(mode):
    d = mode == "dark"
    v = dict(
        base="#130f0c" if d else "#fbf3e7",
        b1="rgba(244,114,48,.30)" if d else "rgba(244,114,48,.42)",
        b2="rgba(0,184,148,.20)" if d else "rgba(0,184,148,.28)",
        b3="rgba(242,166,0,.20)" if d else "rgba(247,190,60,.50)",
        b4="rgba(106,76,226,.18)" if d else "rgba(238,127,172,.30)",
        glass="rgba(255,255,255,.06)" if d else "rgba(255,255,255,.58)",
        glass2="rgba(255,255,255,.10)" if d else "rgba(255,255,255,.78)",
        edge="rgba(255,255,255,.13)" if d else "rgba(255,255,255,.85)",
        shadow="0 10px 36px rgba(0,0,0,.40)" if d else "0 10px 36px rgba(140,70,15,.12)",
        grain=".16" if d else ".20",
        blend="overlay" if d else "multiply",
        side="rgba(24,18,14,.55)" if d else "rgba(255,248,238,.55)",
        hover="rgba(255,255,255,.08)" if d else "rgba(244,114,48,.10)",
        active="rgba(244,114,48,.22)" if d else "rgba(244,114,48,.16)",
        title="linear-gradient(100deg,#ffd27a 0%,#ff8a4c 55%,#ff6b8b 100%)" if d
        else "linear-gradient(100deg,#b8460c 0%,#d9540f 50%,#b32a4a 100%)",
        chip="rgba(255,255,255,.08)" if d else "rgba(255,255,255,.65)",
    )
    return f"""
<style>
@import url('https://fonts.googleapis.com/css2?family=Plus+Jakarta+Sans:wght@400;500;600;700;800&display=swap');
html, body, [class*="st-"], .stApp {{ font-family: 'Plus Jakarta Sans', 'Segoe UI', system-ui, sans-serif; }}
/* Ikon Material memakai ligatur: tanpa font aslinya, nama ikon tampil sebagai teks. */
span[data-testid="stIconMaterial"] {{ font-family: 'Material Symbols Rounded'; }}

/* ---------- latar: gradien berlapis + butiran (grain) ---------- */
.stApp {{
  background:
    radial-gradient(60rem 40rem at 8% -8%, {v['b1']}, transparent 60%),
    radial-gradient(48rem 36rem at 100% 4%, {v['b3']}, transparent 58%),
    radial-gradient(56rem 40rem at 96% 100%, {v['b2']}, transparent 60%),
    radial-gradient(40rem 30rem at 0% 96%, {v['b4']}, transparent 60%),
    {v['base']};
  background-attachment: fixed;
}}
.stApp::before {{
  content: ""; position: fixed; inset: 0; z-index: 0; pointer-events: none;
  background-image: url("{GRAIN_URI}"); background-size: 220px 220px;
  opacity: {v['grain']}; mix-blend-mode: {v['blend']};
}}
header[data-testid="stHeader"] {{ background: transparent; }}
.block-container {{ padding-top: 2.2rem; padding-bottom: 4rem; max-width: 1280px; }}

/* ---------- sidebar kaca + navigasi bergaya website ---------- */
section[data-testid="stSidebar"] {{
  background: {v['side']};
  -webkit-backdrop-filter: blur(22px) saturate(140%); backdrop-filter: blur(22px) saturate(140%);
  border-right: 1px solid {v['edge']};
}}
section[data-testid="stSidebar"] > div {{ background: transparent; }}
[data-testid="stSidebarNav"] {{ padding-top: .4rem; }}
[data-testid="stNavSectionHeader"] {{
  font-size: .70rem; letter-spacing: .14em; text-transform: uppercase; font-weight: 700; opacity: .6;
  margin: 1.1rem 0 .3rem .4rem;
}}
[data-testid="stSidebarNavLink"] {{
  border-radius: 12px; padding: .55rem .75rem; margin: 2px 0; font-weight: 600;
  transition: background .15s ease, transform .15s ease; border: 1px solid transparent;
}}
[data-testid="stSidebarNavLink"]:hover {{ background: {v['hover']}; transform: translateX(2px); }}
[data-testid="stSidebarNavLink"][aria-current="page"] {{
  background: {v['active']}; border-color: {v['edge']}; font-weight: 800;
  box-shadow: inset 3px 0 0 #f47230, {v['shadow']};
}}
.side-foot {{ font-size: .74rem; opacity: .7; line-height: 1.5; padding: .4rem .2rem; }}
.side-foot b {{ font-weight: 700; }}

/* ---------- hero identitas di setiap halaman ---------- */
.hero {{
  position: relative; overflow: hidden; border-radius: 24px; padding: 1.5rem 1.8rem 1.35rem; margin-bottom: 1.4rem;
  background: {v['glass']}; border: 1px solid {v['edge']}; box-shadow: {v['shadow']};
  -webkit-backdrop-filter: blur(18px) saturate(150%); backdrop-filter: blur(18px) saturate(150%);
}}
.hero::after {{
  content: ""; position: absolute; right: -60px; top: -80px; width: 280px; height: 280px; border-radius: 50%;
  background: radial-gradient(circle at 30% 30%, rgba(247,162,27,.55), rgba(229,72,31,.0) 70%); pointer-events: none;
}}
.hero-brand {{ display: flex; align-items: center; gap: .65rem; font-weight: 700; font-size: .82rem;
  letter-spacing: .08em; text-transform: uppercase; opacity: .85; }}
.hero-brand small {{ display: block; letter-spacing: .02em; text-transform: none; font-weight: 500; opacity: .75; font-size: .78rem; }}
.hero h1 {{
  margin: .75rem 0 .15rem; padding: 0; font-size: 2.15rem; line-height: 1.15; font-weight: 800; letter-spacing: -.02em;
  background: {v['title']}; -webkit-background-clip: text; background-clip: text; color: transparent;
}}
.hero p {{ margin: 0; opacity: .8; font-size: .98rem; }}
.chips {{ display: flex; flex-wrap: wrap; gap: .45rem; margin-top: .9rem; }}
.chip {{ display: inline-flex; align-items: center; gap: .4rem; font-size: .78rem; font-weight: 600; padding: .28rem .7rem; border-radius: 999px; background: {v['chip']};
  border: 1px solid {v['edge']}; -webkit-backdrop-filter: blur(8px); backdrop-filter: blur(8px); }}

/* ---------- kartu & panel kaca ---------- */
[class*="st-key-card_"], [class*="st-key-panel_"] {{
  background: {v['glass']}; border: 1px solid {v['edge']}; border-radius: 20px; box-shadow: {v['shadow']};
  -webkit-backdrop-filter: blur(16px) saturate(150%); backdrop-filter: blur(16px) saturate(150%);
  padding: .9rem 1.05rem; transition: transform .18s ease, background .18s ease;
}}
[class*="st-key-card_"]:hover {{ transform: translateY(-2px); background: {v['glass2']}; }}
[class*="st-key-panel_"] {{ padding: .6rem .8rem .3rem; }}
/* Tombol "Reset zoom" Plotly: warna hover bawaannya putih sehingga teks tak terbaca di mode gelap. */
.js-plotly-plot .updatemenu-button:hover .updatemenu-item-rect {{ fill: {v['hover']} !important; stroke: #f47230 !important; }}
[data-testid="stMetricValue"] {{ font-weight: 800; letter-spacing: -.02em; }}
[data-testid="stMetricLabel"] {{ font-weight: 600; opacity: .8; }}
[data-testid="stExpander"] {{ background: {v['glass']}; border: 1px solid {v['edge']} !important; border-radius: 16px;
  -webkit-backdrop-filter: blur(12px); backdrop-filter: blur(12px); }}
[data-testid="stDataFrame"] {{ border-radius: 16px; overflow: hidden; border: 1px solid {v['edge']}; }}
[data-testid="stAlert"] {{ border-radius: 16px; -webkit-backdrop-filter: blur(10px); backdrop-filter: blur(10px); }}
h2, h3 {{ font-weight: 800 !important; letter-spacing: -.01em; }}
.stButton > button {{ border-radius: 12px; font-weight: 700; background: {v['glass']}; border: 1px solid {v['edge']};
  -webkit-backdrop-filter: blur(10px); backdrop-filter: blur(10px); }}
.stButton > button:hover {{ background: {v['glass2']}; border-color: #f47230; }}
</style>
"""


def hero_html(title, subtitle, chips):
    chips_html = "".join(f'<span class="chip">{c}</span>' for c in chips)
    return (f'<div class="hero"><div class="hero-brand">{mark_svg_inline()}'
            f'<div>{COMPANY}<small>{TAGLINE}</small></div></div>'
            f'<h1>{title}</h1><p>{subtitle}</p><div class="chips">{chips_html}</div></div>')
