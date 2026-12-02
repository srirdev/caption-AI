"""Downloads the caption fonts used by the editor into backend/fonts/.

The render service draws text with libass, which can only use fonts that
exist on the server – not fonts installed on a user's computer. This script
fetches the same families (and weights) the editor loads from Google Fonts,
as static TTF files. All are licensed under the SIL Open Font License or
Apache 2.0, which allow redistribution.

Arial is proprietary, so it is substituted with Arimo (metric-compatible).

Usage:  python scripts/download_fonts.py
"""

import re
import sys
import urllib.request
from pathlib import Path

FONT_DIR = Path(__file__).resolve().parent.parent / "fonts"

# Mirrors the <link> tags in index.html (plus Arimo for Arial).
SANS_WEIGHTS = "400;500;600;700;800;900"
FAMILIES = {
    "Poppins": "ital,wght@0,400;0,500;0,600;0,700;0,800;0,900;1,400;1,700;1,800",
    "Montserrat": f"ital,wght@{';'.join(f'0,{w}' for w in SANS_WEIGHTS.split(';'))};{';'.join(f'1,{w}' for w in SANS_WEIGHTS.split(';'))}",
    "Roboto": f"ital,wght@{';'.join(f'0,{w}' for w in SANS_WEIGHTS.split(';'))};{';'.join(f'1,{w}' for w in SANS_WEIGHTS.split(';'))}",
    "Open Sans": "ital,wght@0,400;0,500;0,600;0,700;0,800;1,400;1,500;1,600;1,700;1,800",
    "Bebas Neue": "wght@400",
    "Anton": "wght@400",
    "Oswald": "wght@400;500;600;700",
    "Playfair Display": f"ital,wght@{';'.join(f'0,{w}' for w in SANS_WEIGHTS.split(';'))};{';'.join(f'1,{w}' for w in SANS_WEIGHTS.split(';'))}",
    "Roboto Mono": "ital,wght@0,400;0,500;0,600;0,700;1,400;1,500;1,600;1,700",
    "Noto Sans Tamil": f"wght@{SANS_WEIGHTS}",
    "Noto Sans Devanagari": "wght@400;500;600",
    "Noto Sans Malayalam": "wght@400;500;600",
    "Noto Sans Telugu": "wght@400;500;600",
    "Noto Sans Kannada": "wght@400;500;600",
    "Arimo": "ital,wght@0,400;0,700;1,400;1,700",
}

FACE_RE = re.compile(
    r"font-style:\s*(\w+);\s*font-weight:\s*(\d+);[^}]*?src:\s*url\((https://[^)]+\.ttf)\)", re.S
)


def fetch(url: str) -> bytes:
    # A plain user agent makes Google Fonts serve static TTF files.
    request = urllib.request.Request(url, headers={"User-Agent": "CaptionCraft-font-setup/1.0"})
    with urllib.request.urlopen(request, timeout=60) as response:
        return response.read()


def main() -> int:
    FONT_DIR.mkdir(exist_ok=True)
    total = 0
    for family, axes in FAMILIES.items():
        css = fetch(f"https://fonts.googleapis.com/css2?family={family.replace(' ', '+')}:{axes}").decode()
        seen = set()
        for style, weight, url in FACE_RE.findall(css):
            # The CSS repeats a face per unicode subset only for woff2; TTF has one URL per face.
            if (style, weight) in seen:
                continue
            seen.add((style, weight))
            # Flat directory: libass's fontsdir is not recursive. The family is the
            # file-name prefix (see app/render/fonts.py).
            path = FONT_DIR / f"{family.replace(' ', '')}-{weight}{'-italic' if style == 'italic' else ''}.ttf"
            if not path.exists():
                path.write_bytes(fetch(url))
            total += 1
        print(f"{family}: {len(seen)} face(s)")
    print(f"{total} font files in {FONT_DIR}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
