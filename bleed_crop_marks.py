"""
Registration crop marks in the gutter (not on die-cut card edges).

Draws axis-aligned ticks at deduplicated card corners: outward directions from each card
are summed so shared corners between two cards become a single T/L segment instead of
opposing strokes. Four-way meetings get a small “+”. Marks touching the page edge use
longer strokes and slightly heavier line weight so they read in the margin.

Designed for reuse from fix_corner_bleed and (later) add-black-border.
"""

from __future__ import annotations

from collections import defaultdict
from io import BytesIO

import pikepdf
from reportlab.pdfgen import canvas

# Single stroke gray for inner “+” marks and for outer gutter legs (same value).
# (Length/stroke weight differ; contrast on white vs black can make it *look* different.)
CROP_GRAY = 0.52

# Page-edge corners only: optional second leg back *into* the card/bleed (opposite to gutter).
# Set to 0 to turn off inward legs (original behavior).
OUTER_INWARD_TICK = 8.0

# Inward leg color on page-edge marks. Defaults to CROP_GRAY so it matches inner marks;
# bump (e.g. 0.64) if the inward tick is hard to see on black while keeping gutter legs CROP_GRAY.
CROP_GRAY_OUTER_INWARD = CROP_GRAY

# Inner gutter corners (between cards): shorter ticks
INNER_TICK = 4.5
INNER_STROKE = 0.28

# Page-edge corners: extend further into margin / gutter
OUTER_TICK = 12.0
OUTER_STROKE = 0.38

# How close (pt) a corner must be to MediaBox to count as “outer”
EDGE_TOL = 3.5


def _corner_key(vx: float, vy: float) -> tuple[float, float]:
    return (round(vx, 1), round(vy, 1))


def _is_outer_corner(
    vx: float, vy: float, llx: float, lly: float, urx: float, ury: float
) -> bool:
    return (
        vx - llx <= EDGE_TOL
        or urx - vx <= EDGE_TOL
        or vy - lly <= EDGE_TOL
        or ury - vy <= EDGE_TOL
    )


def draw_crop_marks_on_canvas(
    c: canvas.Canvas,
    llx: float,
    lly: float,
    urx: float,
    ury: float,
    card_rects: list[tuple[float, float, float, float]],
) -> None:
    """
    Paint crop marks onto an existing ReportLab canvas (PDF user space).
    Call after any underlayers on the same page so marks are topmost.
    """
    dirs_at: dict[tuple[float, float], list[tuple[int, int]]] = defaultdict(list)
    pos_at: dict[tuple[float, float], tuple[float, float]] = {}

    for x, y, w, h in card_rects:
        corners = [
            (x, y, -1, -1),
            (x + w, y, 1, -1),
            (x, y + h, -1, 1),
            (x + w, y + h, 1, 1),
        ]
        for vx, vy, sx, sy in corners:
            k = _corner_key(vx, vy)
            dirs_at[k].append((sx, sy))
            pos_at.setdefault(k, (vx, vy))

    c.setLineCap(1)  # round caps — slightly friendlier at zoom

    for k, dirs in dirs_at.items():
        vx, vy = pos_at[k]
        sx = sum(d[0] for d in dirs)
        sy = sum(d[1] for d in dirs)
        sh = 0 if abs(sx) < 1e-9 else (1 if sx > 0 else -1)
        sv = 0 if abs(sy) < 1e-9 else (1 if sy > 0 else -1)

        outer = _is_outer_corner(vx, vy, llx, lly, urx, ury)
        tick = OUTER_TICK if outer else INNER_TICK
        lw = OUTER_STROKE if outer else INNER_STROKE

        cx = vx - llx
        cy = vy - lly

        c.setLineWidth(lw)

        if sh == 0 and sv == 0:
            c.setStrokeGray(CROP_GRAY)
            c.line(cx - tick, cy, cx + tick, cy)
            c.line(cx, cy - tick, cx, cy + tick)
        else:
            if sh != 0:
                c.setStrokeGray(CROP_GRAY)
                c.line(cx, cy, cx + sh * tick, cy)
                if outer and OUTER_INWARD_TICK > 0:
                    c.setStrokeGray(CROP_GRAY_OUTER_INWARD)
                    c.line(cx, cy, cx - sh * OUTER_INWARD_TICK, cy)
            if sv != 0:
                c.setStrokeGray(CROP_GRAY)
                c.line(cx, cy, cx, cy + sv * tick)
                if outer and OUTER_INWARD_TICK > 0:
                    c.setStrokeGray(CROP_GRAY_OUTER_INWARD)
                    c.line(cx, cy, cx, cy - sv * OUTER_INWARD_TICK)


def create_crop_mark_overlay_pdf(
    llx: float,
    lly: float,
    urx: float,
    ury: float,
    card_rects: list[tuple[float, float, float, float]],
) -> pikepdf.Pdf:
    """
    Build a one-page PDF (same size as MediaBox) with vector crop marks only.
    card_rects: (x, y, w, h) in PDF user space, y-up, bottom-left of each card.
    """
    pw = urx - llx
    ph = ury - lly
    buf = BytesIO()
    c = canvas.Canvas(buf, pagesize=(pw, ph))
    draw_crop_marks_on_canvas(c, llx, lly, urx, ury, card_rects)
    c.save()
    buf.seek(0)
    return pikepdf.open(buf)
