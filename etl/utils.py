"""Fungsi pembersih nilai (murni Python, tanpa database). Dipakai oleh transform."""
import math
import re
from datetime import date


class BadValue(ValueError):
    """Nilai ada tetapi formatnya tidak valid (aturan VAL-01)."""


def is_blank(v) -> bool:
    if v is None:
        return True
    if isinstance(v, float) and math.isnan(v):
        return True
    return str(v).strip().lower() in ("", "nan", "none", "nat", "null")


_ISO = re.compile(r"^(\d{4})-(\d{1,2})-(\d{1,2})(?:[ T].*)?$")
_DMY = re.compile(r"^(\d{1,2})/(\d{1,2})/(\d{4})$")


def parse_date(v):
    """STD-01: terima 'dd/mm/yyyy', 'yyyy-mm-dd', atau 'yyyy-mm-dd hh:mm:ss'. Gagal -> None."""
    if is_blank(v):
        return None
    s = str(v).strip()
    try:
        m = _ISO.match(s)
        if m:
            return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        m = _DMY.match(s)
        if m:
            return date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
    except ValueError:
        return None
    return None


def clean_id(v):
    """CLN-01: trim, huruf kapital, buang karakter selain A-Z 0-9 _ -."""
    if is_blank(v):
        return None
    s = re.sub(r"[^A-Z0-9_\-]", "", str(v).strip().upper())
    return s or None


_BAD_CHARS = re.compile(r"[^0-9A-Za-zÀ-ÿ .,'/&()\-]")


def clean_text(v):
    """CLN-01: trim, rapikan spasi, buang karakter khusus pada nama/alamat."""
    if is_blank(v):
        return None
    s = re.sub(r"\s+", " ", _BAD_CHARS.sub("", str(v))).strip()
    return s or None


def to_float(v):
    """Angka biasa ('25.5'). Kosong -> None. Tidak valid -> BadValue."""
    if is_blank(v):
        return None
    try:
        x = float(str(v).strip())
    except ValueError:
        raise BadValue(f"bukan angka: {v!r}")
    if math.isnan(x) or math.isinf(x):
        raise BadValue(f"bukan angka: {v!r}")
    return x


def to_int(v):
    x = to_float(v)
    if x is None:
        return None
    if abs(x - round(x)) > 1e-9:
        raise BadValue(f"harus bilangan bulat: {v!r}")
    return int(round(x))


def parse_idr(v):
    """STD-03: 'Rp 38.000' / '950.000' / '38000' / '38000.0' -> 38000.0 (angka murni, Rupiah)."""
    if is_blank(v):
        return None
    s = re.sub(r"(?i)rp\.?", "", str(v)).replace(" ", "").replace(" ", "")
    if "," in s:                                   # format Indonesia: 1.234,50
        s = s.replace(".", "").replace(",", ".")
    elif re.fullmatch(r"-?\d{1,3}(\.\d{3})+", s):   # pemisah ribuan: 38.000
        s = s.replace(".", "")
    try:
        x = float(s)
    except ValueError:
        raise BadValue(f"nilai uang tidak valid: {v!r}")
    if math.isnan(x) or math.isinf(x):
        raise BadValue(f"nilai uang tidak valid: {v!r}")
    return x
