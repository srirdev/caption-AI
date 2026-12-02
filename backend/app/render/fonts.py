"""Server-side font registry for libass rendering.

Fonts live in backend/fonts (see scripts/download_fonts.py) – the same
families the editor loads from Google Fonts, so text shapes and measures the
same way in the browser preview and in the exported video.

FFmpeg's ass filter loads them via `fontsdir` (see ass_fontsdir_arg).

This module reads each TTF directly (name, OS/2, head and cmap tables) to:
  * pick the face the browser would pick for a family/weight/style
    (CSS font-matching rules, incl. synthetic bold/italic),
  * fall back per character cluster to Noto Sans <script> for Indic text, the
    way the editor's CSS font stack does,
  * convert CSS font-size (em, px) to ASS font size, which libass interprets
    via the font's usWinAscent + usWinDescent (VSFilter compatibility).
"""

import logging
import struct
import unicodedata
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from .. import config

logger = logging.getLogger("captioncraft.fonts")

# Arial is proprietary; Arimo is metric-compatible and freely licensed.
FAMILY_ALIASES = {"arial": "Arimo"}
# Same order as the CSS stacks in src/data/captionFonts.js.
FALLBACK_FAMILIES = ["Noto Sans Tamil", "Noto Sans Devanagari", "Noto Sans Malayalam", "Noto Sans Telugu", "Noto Sans Kannada"]
DEFAULT_FAMILY = "Poppins"
JOINERS = {0x200C, 0x200D}


@dataclass(frozen=True)
class Face:
    path: Path
    family: str  # CSS family without spaces (file-name prefix)
    ass_name: str  # legacy family (name ID 1) – what libass matches with \fn
    weight: int
    italic: bool
    units_per_em: int
    win_ascent: int
    win_descent: int
    coverage: tuple  # sorted ((start, end), ...) code point ranges

    def covers(self, cp: int) -> bool:
        lo, hi = 0, len(self.coverage) - 1
        while lo <= hi:
            mid = (lo + hi) // 2
            start, end = self.coverage[mid]
            if cp < start:
                hi = mid - 1
            elif cp > end:
                lo = mid + 1
            else:
                return True
        return False

    def ass_size(self, em_px: float) -> float:
        """ASS \\fs that renders this face at a CSS font-size of em_px."""
        return em_px * (self.win_ascent + self.win_descent) / self.units_per_em

    def ascent_px(self, em_px: float) -> float:
        """Distance from the top of libass's line box to the baseline."""
        return em_px * self.win_ascent / self.units_per_em


# ---- TTF parsing -----------------------------------------------------------------


def _tables(data: bytes) -> dict:
    count = struct.unpack_from(">H", data, 4)[0]
    tables = {}
    for i in range(count):
        tag, _checksum, offset, length = struct.unpack_from(">4sIII", data, 12 + 16 * i)
        tables[tag.decode("latin-1")] = (offset, length)
    return tables


def _names(data: bytes, offset: int) -> dict:
    _fmt, count, string_offset = struct.unpack_from(">HHH", data, offset)
    names: dict[int, str] = {}
    for i in range(count):
        platform, encoding, language, name_id, length, str_off = struct.unpack_from(">HHHHHH", data, offset + 6 + 12 * i)
        raw = data[offset + string_offset + str_off: offset + string_offset + str_off + length]
        if platform == 3 and encoding in (0, 1) and language == 0x409:
            names[name_id] = raw.decode("utf-16-be", errors="replace")
        elif platform == 1 and name_id not in names:
            names.setdefault(name_id, raw.decode("latin-1", errors="replace"))
    return names


def _coverage(data: bytes, offset: int) -> tuple:
    _version, count = struct.unpack_from(">HH", data, offset)
    subtables = {}
    for i in range(count):
        platform, encoding, sub_offset = struct.unpack_from(">HHI", data, offset + 4 + 8 * i)
        subtables[(platform, encoding)] = offset + sub_offset
    ranges: list[tuple[int, int]] = []
    if (3, 10) in subtables and struct.unpack_from(">H", data, subtables[(3, 10)])[0] == 12:
        base = subtables[(3, 10)]
        groups = struct.unpack_from(">I", data, base + 12)[0]
        for g in range(groups):
            start, end, _glyph = struct.unpack_from(">III", data, base + 16 + 12 * g)
            ranges.append((start, end))
    else:
        base = subtables.get((3, 1)) or subtables.get((0, 3)) or next(iter(subtables.values()))
        if struct.unpack_from(">H", data, base)[0] == 4:
            seg_count = struct.unpack_from(">H", data, base + 6)[0] // 2
            ends = struct.unpack_from(f">{seg_count}H", data, base + 14)
            starts = struct.unpack_from(f">{seg_count}H", data, base + 16 + 2 * seg_count)
            ranges = [(s, e) for s, e in zip(starts, ends) if s != 0xFFFF]
    ranges.sort()
    merged: list[list[int]] = []
    for start, end in ranges:
        if merged and start <= merged[-1][1] + 1:
            merged[-1][1] = max(merged[-1][1], end)
        else:
            merged.append([start, end])
    return tuple((s, e) for s, e in merged)


def family_key(name: str) -> str:
    return "".join(name.split()).lower()


def read_face(path: Path) -> Face:
    data = path.read_bytes()
    tables = _tables(data)
    names = _names(data, tables["name"][0])
    units_per_em = struct.unpack_from(">H", data, tables["head"][0] + 18)[0]
    os2 = tables["OS/2"][0]
    weight = struct.unpack_from(">H", data, os2 + 4)[0]
    fs_selection = struct.unpack_from(">H", data, os2 + 62)[0]
    win_ascent, win_descent = struct.unpack_from(">HH", data, os2 + 74)
    # Static instances don't always carry name ID 16, so the file-name prefix
    # written by scripts/download_fonts.py ("NotoSansTamil-800.ttf") is authoritative.
    family = path.stem.split("-")[0]
    return Face(
        path=path,
        family=family,
        ass_name=names.get(1) or family,
        weight=weight,
        italic=bool(fs_selection & 1),
        units_per_em=units_per_em,
        win_ascent=win_ascent,
        win_descent=win_descent,
        coverage=_coverage(data, tables["cmap"][0]),
    )


# ---- Registry ----------------------------------------------------------------------


@lru_cache(maxsize=1)
def registry() -> dict[str, list[Face]]:
    faces: dict[str, list[Face]] = {}
    for path in sorted(config.FONT_DIR.glob("*.ttf")):
        try:
            face = read_face(path)
        except Exception:  # noqa: BLE001 – a broken file shouldn't stop rendering
            logger.warning("Skipping unreadable font %s", path.name)
            continue
        faces.setdefault(family_key(face.family), []).append(face)
    return faces


def fonts_available() -> bool:
    return bool(registry())


def _weight_order(desired: int, weights: list[int]) -> list[int]:
    """CSS Fonts 4 font-weight matching order."""
    if desired in weights:
        return [desired]
    lighter = sorted((w for w in weights if w < desired), reverse=True)
    heavier = sorted(w for w in weights if w > desired)
    if 400 <= desired <= 500:
        between = sorted(w for w in heavier if w <= 500)
        return between + lighter + [w for w in heavier if w > 500]
    return heavier + lighter if desired > 500 else lighter + heavier


@dataclass(frozen=True)
class FaceChoice:
    face: Face
    ass_bold: int  # value for \b – the face's own weight, or the requested one for synthetic bold
    ass_italic: bool


@lru_cache(maxsize=512)
def choose_face(family: str, weight: int, italic: bool) -> FaceChoice:
    faces_by_family = registry()
    name = FAMILY_ALIASES.get(family.strip().lower(), family.strip())
    faces = faces_by_family.get(family_key(name)) or faces_by_family.get(family_key(DEFAULT_FAMILY))
    if not faces:
        raise LookupError("No caption fonts are installed on the server. Run scripts/download_fonts.py.")
    styled = [f for f in faces if f.italic == italic] or faces
    best_weight = _weight_order(weight, sorted({f.weight for f in styled}))[0]
    face = next(f for f in styled if f.weight == best_weight)
    synthetic_bold = weight >= 600 and face.weight < 600  # Browsers embolden in this case too.
    return FaceChoice(face=face, ass_bold=weight if synthetic_bold else face.weight, ass_italic=italic)


def clusters(text: str) -> list[str]:
    """Splits text so combining marks / viramas / joiners stay with their base character."""
    out: list[str] = []
    for ch in text:
        if out and (unicodedata.category(ch) in ("Mn", "Mc", "Me") or ord(ch) in JOINERS or ord(out[-1][-1]) in JOINERS):
            out[-1] += ch
        else:
            out.append(ch)
    return out


def font_runs(text: str, family: str, weight: int, italic: bool) -> list[tuple[FaceChoice, str]]:
    """Splits text into runs drawn with one face each (primary font, else Indic fallbacks)."""
    primary = choose_face(family, weight, italic)
    runs: list[tuple[FaceChoice, str]] = []
    for cluster in clusters(text):
        cps = [ord(c) for c in cluster if ord(c) not in JOINERS]
        choice = primary
        if cps and not all(primary.face.covers(cp) for cp in cps):
            for fallback in FALLBACK_FAMILIES:
                candidate = choose_face(fallback, weight, italic)
                if all(candidate.face.covers(cp) for cp in cps):
                    choice = candidate
                    break
        if runs and runs[-1][0] == choice:
            runs[-1] = (choice, runs[-1][1] + cluster)
        else:
            runs.append((choice, cluster))
    return runs


def ass_fontsdir_arg() -> str:
    """fontsdir value for FFmpeg's ass filter (escaped for the filtergraph).

    libass loads every font in this flat directory and matches \fn against
    their family names before consulting any system font provider.
    """
    # Inside a quoted filter value a quote can't be escaped: close, escape, reopen.
    return "'" + config.FONT_DIR.as_posix().replace("'", "'\''").replace(":", r"\:") + "'"
