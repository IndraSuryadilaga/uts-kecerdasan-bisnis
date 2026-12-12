"""Palet warna (tervalidasi dengan validate_palette.js, mode terang & gelap) dan format angka Indonesia."""

SERIES = {   # slot kategorikal 1-4, urutan tetap: biru, oranye, aqua, kuning
    "light": ["#257de0", "#f47230", "#00b894", "#f2a600"],
    "dark":  ["#338ced", "#e76624", "#00a888", "#d28e05"],
}
INK2 = {"light": "#666666", "dark": "#9c9c9c"}          # teks sekunder: sumbu, target
AXIS = {"light": "#c2c2c2", "dark": "#474747"}
GRID = "rgba(128,128,128,0.18)"                           # hairline netral, aman di kedua mode
STATUS = {"good": "#0aac23", "bad": "#dc3c3d", "none": "#9c9c9c"}   # status tetap, tidak ikut tema
ICON = {"good": ":material/check_circle:", "bad": ":material/cancel:", "none": ":material/remove:"}  # ikon + label: warna tidak berdiri sendiri
LABEL = {"good": "Sesuai target", "bad": "Di luar target", "none": "Belum ada data"}


def detect_mode(st):
    """'light' / 'dark' dari tema Streamlit; default light jika versi Streamlit tidak mendukung."""
    try:
        t = st.context.theme.type
        return t if t in ("light", "dark") else "light"
    except Exception:
        return "light"


def id_num(v, decimals=0):
    """1234567.891 -> '1.234.567,9' (format Indonesia)."""
    if v is None or v != v:
        return "-"
    s = f"{v:,.{decimals}f}"
    return s.replace(",", "\u0000").replace(".", ",").replace("\u0000", ".")


def rp(v, decimals=0):
    return "-" if v is None or v != v else "Rp " + id_num(v, decimals)


def rp_short(v):
    if v is None or v != v:
        return "-"
    a = abs(v)
    if a >= 1e9:
        return f"Rp {id_num(v / 1e9, 2)} miliar"
    if a >= 1e6:
        return f"Rp {id_num(v / 1e6, 1)} juta"
    return rp(v)


def pct(v, decimals=1):
    return "-" if v is None or v != v else f"{id_num(v, decimals)}%"
