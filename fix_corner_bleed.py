"""
For MTGPrint PDFs with built-in edge bleed: detect card images that need corner patches
and draw quarter-circle overlays on top at each card corner (same gray-black as
add-black-border.py: RGB 0.08).

- Classic frames / rounded mask: corners are mostly near-white.
- Some exports (e.g. transparency shown as gray/white checker): corners mix mid-neutral
  gray with a little white; full-bleed art stays skipped.
"""

from __future__ import annotations

from io import BytesIO
from pathlib import Path

import pikepdf
from pikepdf import Name, PdfImage
from PIL import Image
from reportlab.graphics import renderPDF
from reportlab.graphics.shapes import Drawing, Wedge
from reportlab.lib.colors import Color
from reportlab.lib.units import mm

# Match add-black-border.py bleed fill (not pure black)
BLEED_FILL = Color(0.08, 0.08, 0.08, 1)
from reportlab.pdfgen import canvas

from bleed_common import image_card_placements_from_page, page_size_pts
from bleed_crop_marks import create_crop_mark_overlay_pdf

IN_DIR = Path("in2")
OUT_DIR = Path("out2")

# Cover typical rounded white + a little margin (PDF points)
CORNER_RADIUS = 4.0 * mm

# Small square at each bitmap corner: fraction of min(width, height)
CORNER_SAMPLE_FRAC = 0.06
# RGB channel threshold for "white"
WHITE_RGB_MIN = 236
# Need strong white in at least two corners; avoids full-art false positives
MIN_MAX_WHITE = 0.38
MIN_CORNERS_HIGH = 2
HIGH_WHITE = 0.45

# Transparency “checkerboard” in exports: light grays + some white in corners, not full-art
CHECKER_MIDGRAY_MIN = 0.28
CHECKER_WHITE_MIN = 0.03
CHECKER_WHITE_MAX = 0.42
CHECKER_MIN_CORNERS = 2


def _corner_white_fractions(im: Image.Image) -> list[float]:
    """Per-corner fraction of near-white pixels (TL, TR, BL, BR in image pixel space)."""
    im = im.convert("RGBA")
    w, h = im.size
    rw = max(8, int(min(w, h) * CORNER_SAMPLE_FRAC))
    boxes = [
        (0, 0, rw, rw),
        (w - rw, 0, w, rw),
        (0, h - rw, w, h),
        (w - rw, h - rw, w, h),
    ]
    out: list[float] = []
    for box in boxes:
        reg = im.crop(box)
        pix = reg.load()
        white = total = 0
        for yy in range(reg.height):
            for xx in range(reg.width):
                r, g, b, a = pix[xx, yy]
                if a < 40:
                    continue
                total += 1
                if r >= WHITE_RGB_MIN and g >= WHITE_RGB_MIN and b >= WHITE_RGB_MIN:
                    white += 1
        out.append(white / max(1, total))
    return out


def _corner_midgray_fractions(im: Image.Image) -> list[float]:
    """
    Fraction of opaque pixels per corner that look like neutral “checker” grays
    (not white, not dark art): channels similar and in a mid-light band.
    """
    im = im.convert("RGBA")
    w, h = im.size
    rw = max(8, int(min(w, h) * CORNER_SAMPLE_FRAC))
    boxes = [
        (0, 0, rw, rw),
        (w - rw, 0, w, rw),
        (0, h - rw, w, h),
        (w - rw, h - rw, w, h),
    ]
    out: list[float] = []
    for box in boxes:
        reg = im.crop(box)
        pix = reg.load()
        mid = total = 0
        for yy in range(reg.height):
            for xx in range(reg.width):
                r, g, b, a = pix[xx, yy]
                if a < 40:
                    continue
                total += 1
                mx, mn = max(r, g, b), min(r, g, b)
                if mx - mn > 25:
                    continue
                if r < 165 or g < 165 or b < 165:
                    continue
                if r > 235 and g > 235 and b > 235:
                    continue
                mid += 1
        out.append(mid / max(1, total))
    return out


def needs_white_corner_overlay(im: Image.Image) -> bool:
    fr = _corner_white_fractions(im)
    if max(fr) < MIN_MAX_WHITE:
        return False
    if sum(1 for x in fr if x >= HIGH_WHITE) < MIN_CORNERS_HIGH:
        return False
    return True


def needs_checker_placeholder_overlay(im: Image.Image) -> bool:
    """Gray/white checker-style transparency preview in corners (e.g. Arcane Signet exports)."""
    whites = _corner_white_fractions(im)
    mids = _corner_midgray_fractions(im)
    hits = 0
    for wfr, mfr in zip(whites, mids):
        if mfr >= CHECKER_MIDGRAY_MIN and CHECKER_WHITE_MIN <= wfr <= CHECKER_WHITE_MAX:
            hits += 1
    return hits >= CHECKER_MIN_CORNERS


def needs_corner_overlay(im: Image.Image) -> bool:
    return needs_white_corner_overlay(im) or needs_checker_placeholder_overlay(im)


def _wedges_for_card_rect(
    x: float, y: float, w: float, h: float, r: float
) -> list[tuple[float, float, float, float, float]]:
    """
    Quarter-discs centered on each card corner, covering the *interior* quadrant (into the
    card). Rounded-corner white sits just inside the image bbox at each vertex, not outside it.
    Angles CCW from +x, y-up (reportlab.graphics.shapes.Wedge).
    """
    return [
        (x, y, r, 0.0, 90.0),  # BL → NE into card
        (x + w, y, r, 90.0, 180.0),  # BR → NW into card
        (x, y + h, r, 270.0, 360.0),  # TL → SE into card
        (x + w, y + h, r, 180.0, 270.0),  # TR → SW into card
    ]


def _build_corner_overlay_pdf(
    page_width: float, page_height: float, wedges: list[tuple[float, float, float, float, float]]
):
    d = Drawing(page_width, page_height)
    for cx, cy, rad, a0, a1 in wedges:
        d.add(
            Wedge(
                cx,
                cy,
                rad,
                a0,
                a1,
                fillColor=BLEED_FILL,
                strokeWidth=0,
                strokeColor=BLEED_FILL,
            )
        )
    buf = BytesIO()
    c = canvas.Canvas(buf, pagesize=(page_width, page_height))
    renderPDF.draw(d, c, 0, 0)
    c.save()
    buf.seek(0)
    return pikepdf.open(buf)


def process_pdf(in_path: Path, out_path: Path) -> None:
    with pikepdf.open(in_path) as pdf:
        for page in pdf.pages:
            placements = image_card_placements_from_page(page)
            if not placements:
                continue

            rects = [(x, y, w, h) for x, y, w, h, _ in placements]

            need_by_name: dict[Name, bool] = {}
            xo = page.resources.get(Name("/XObject"))
            if xo is not None:
                for _x, _y, _w, _h, nm in placements:
                    if nm in need_by_name:
                        continue
                    pil = PdfImage(xo[nm]).as_pil_image()
                    need_by_name[nm] = needs_corner_overlay(pil)

            pw, ph = page_size_pts(page)
            wedges: list[tuple[float, float, float, float, float]] = []
            r = float(CORNER_RADIUS)
            for x, y, cw, ch, nm in placements:
                if not need_by_name.get(nm):
                    continue
                wedges.extend(_wedges_for_card_rect(x, y, cw, ch, r))

            if wedges:
                wedge_pdf = _build_corner_overlay_pdf(pw, ph, wedges)
                page.add_overlay(wedge_pdf.pages[0])

            mb = page.mediabox
            llx, lly, urx, ury = float(mb[0]), float(mb[1]), float(mb[2]), float(mb[3])
            crop_pdf = create_crop_mark_overlay_pdf(llx, lly, urx, ury, rects)
            page.add_overlay(crop_pdf.pages[0])

        pdf.save(out_path)


def main() -> None:
    if not IN_DIR.is_dir():
        raise SystemExit(f"Input folder not found: {IN_DIR.resolve()}")

    OUT_DIR.mkdir(parents=True, exist_ok=True)

    pdfs = sorted(
        p for p in IN_DIR.iterdir() if p.is_file() and p.suffix.lower() == ".pdf"
    )
    if not pdfs:
        raise SystemExit(f"No PDF files in {IN_DIR.resolve()}")

    for in_pdf in pdfs:
        out_pdf = OUT_DIR / in_pdf.name
        process_pdf(in_pdf, out_pdf)
        print(f"Wrote {out_pdf}")


if __name__ == "__main__":
    main()
