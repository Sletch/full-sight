"""Draws Full Sight's icons and the installer's pictures. Run it again only when a logo changes:

    python installer/brand/make_images.py

Needs PyMuPDF (to draw the SVGs) and Pillow (to write .ico files): pip install pymupdf pillow. Full Sight itself needs
neither - the pictures it writes are committed.

Writes:
  web/img/fullsight.ico               Full Sight's eye (web/img/eye.svg): shortcuts and the Settings > Apps entry
  installer/brand/setup.ico           the Sletcher Systems keystone arch: the installer's own icon
  installer/brand/wizard-100.png      the installer's welcome and finish pages: the arch and the company name
  installer/brand/wizard-200.png        (the same, for high-DPI screens)
  installer/brand/wizard-small-100.png  the small picture in the corner of every other page
  installer/brand/wizard-small-200.png
  docs/img/banner.png                 the README's banner: the eye, the name, what it is, signed with the arch

The arch is Sletcher Systems' logo, as the company's branding kit draws it: white stones and a mint keystone on the
dark ground. The Sletcher Systems name and the arch are the company's marks; the MIT License covers Full Sight's code,
not them (see TERMS.md).
"""
from pathlib import Path

import fitz  # PyMuPDF
from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
BRAND = ROOT / "installer" / "brand"

GROUND, INK, MINT, MUTED = "#07080A", "#ECEEF2", "#7FE3D8", "#9AA3AE"
# The arch in a 64 box, y down: both halves without joints (small sizes), the jointed stones (large sizes), the keystone.
HALVES = ("M26.918 16.656C18.128 18.966 12 26.911 12 36V54H21.5V36C21.5 31.343 24.567 27.243 29.034 25.928Z"
          "M37.082 16.656C45.872 18.966 52 26.911 52 36V54H42.5V36C42.5 31.343 39.433 27.243 34.966 25.928Z")
STONES = ("M12.011 35.35C12.094 32.785 12.67 30.26 13.708 27.913L22.276 32.039C21.846 33.094 21.591 34.212 21.52 35.35Z"
          "M14.272 26.741C15.46 24.466 17.075 22.441 19.029 20.777L24.958 28.212C24.112 28.976 23.397 29.873 22.84 30.867Z"
          "M20.045 19.966C22.102 18.432 24.436 17.308 26.918 16.656L29.034 25.928C27.941 26.249 26.907 26.747 25.974 27.401Z"
          "M37.082 16.656C39.564 17.308 41.898 18.432 43.955 19.966L38.026 27.401C37.093 26.747 36.059 26.249 34.966 25.928Z"
          "M44.971 20.777C46.925 22.441 48.54 24.466 49.728 26.741L41.16 30.867C40.603 29.873 39.888 28.976 39.042 28.212Z"
          "M50.292 27.913C51.33 30.26 51.906 32.785 51.989 35.35L42.48 35.35C42.409 34.212 42.154 33.094 41.724 32.039Z"
          "M12 36.65H21.5V44.675H12Z" "M42.5 36.65H52V44.675H42.5Z" "M12 45.975H21.5V54H12Z" "M42.5 45.975H52V54H42.5Z")
KEYSTONE = "M27.696 14.221C30.538 13.66 33.462 13.66 36.304 14.221L33.431 26.811C32.483 26.663 31.517 26.663 30.569 26.811Z"


def arch(stones: str, x: float, y: float, size: float) -> str:
    """The arch, its 40-wide body scaled to `size` and its top-left corner at x, y."""
    s = size / 40
    return (f'<g transform="translate({x - 12 * s:.3f} {y - 13.8 * s:.3f}) scale({s:.5f})">'
            f'<path fill="{INK}" d="{stones}"/><path fill="{MINT}" d="{KEYSTONE}"/></g>')


def tile(stones: str) -> str:
    """The square mark: the arch on the dark ground with rounded corners (icons, the small wizard picture)."""
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="64" height="64" viewBox="0 0 64 64">'
            f'<rect width="64" height="64" rx="12" fill="{GROUND}"/>{arch(stones, 12, 13.8, 40)}</svg>')


def wizard() -> str:
    """The welcome page picture, 164:314: the jointed arch, the company name, and what this is."""
    w, h = 202, 386
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">'
            f'<rect width="{w}" height="{h}" fill="{GROUND}"/>{arch(STONES, (w - 96) / 2, 104, 96)}'
            f'<text x="{w / 2}" y="246" text-anchor="middle" font-family="Helvetica" font-weight="bold" font-size="17" fill="{INK}">Sletcher Systems</text>'
            f'<rect x="{w / 2 - 14}" y="260" width="28" height="1.5" fill="{MUTED}" opacity=".5"/>'
            f'<text x="{w / 2}" y="284" text-anchor="middle" font-family="Helvetica" font-size="11" fill="{MUTED}">FULL SIGHT</text>'
            f'<text x="{w / 2}" y="300" text-anchor="middle" font-family="Helvetica" font-size="9.5" fill="{MUTED}">SOC + NOC for one Windows PC</text></svg>')


def banner() -> str:
    """The README's banner, 1280x320 (the eye goes on top, at 110, 85, 150 wide - see main)."""
    w, h = 1280, 320
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">'
            f'<rect width="{w}" height="{h}" fill="{GROUND}"/>'
            f'<text x="300" y="148" font-family="Helvetica" font-weight="bold" font-size="76" fill="{INK}">FULL <tspan fill="{MINT}">SIGHT</tspan></text>'
            f'<text x="303" y="194" font-family="Helvetica" font-size="25" fill="{MUTED}">Real-time security and network dashboard for one Windows PC</text>'
            f'{arch(STONES, 303, 232, 28)}'
            f'<text x="341" y="256" font-family="Helvetica" font-weight="bold" font-size="18" fill="{INK}">Sletcher Systems</text></svg>')


def draw(svg: str, px_w: int, px_h: int | None = None) -> Image.Image:
    page = fitz.open(stream=svg.encode("utf8"), filetype="svg")[0]
    zoom = px_w / page.rect.width
    pix = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom), alpha=True)
    img = Image.frombytes("RGBA", (pix.width, pix.height), pix.samples)
    return img if px_h is None else img.resize((px_w, px_h), Image.LANCZOS)


def ico(svg_for: callable, path: Path, sizes=(16, 24, 32, 48, 64, 128, 256)) -> None:
    """Each size drawn at that size, so 16 px is as sharp as it can be."""
    frames = [draw(svg_for(px), px) for px in sizes]
    frames[-1].save(path, format="ICO", sizes=[(px, px) for px in sizes], append_images=frames[:-1])


def main() -> None:
    eye = (ROOT / "web" / "img" / "eye.svg").read_text(encoding="utf8").replace("<svg ", '<svg width="64" height="64" ', 1)
    ico(lambda px: eye, ROOT / "web" / "img" / "fullsight.ico")
    ico(lambda px: tile(HALVES if px <= 32 else STONES), BRAND / "setup.ico")  # joints close up at 32 px and below
    for scale in (1, 2):
        draw(wizard(), 202 * scale).convert("RGB").save(BRAND / f"wizard-{scale}00.png", optimize=True)
        draw(tile(STONES), 58 * scale).save(BRAND / f"wizard-small-{scale}00.png", optimize=True)
    b = draw(banner(), 2560).convert("RGBA")  # drawn at twice the size, for sharp high-DPI screens
    e = draw(eye, 300)
    b.alpha_composite(e, (220, 170))
    (ROOT / "docs" / "img").mkdir(parents=True, exist_ok=True)
    b.convert("RGB").save(ROOT / "docs" / "img" / "banner.png", optimize=True)
    print("wrote fullsight.ico, setup.ico, wizard-100/200.png, wizard-small-100/200.png, docs/img/banner.png")


if __name__ == "__main__":
    main()
