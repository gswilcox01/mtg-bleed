"""Shared PDF helpers for MTG bleed tooling."""

from __future__ import annotations

import pikepdf
from pikepdf import Matrix, Name, Operator
from reportlab.lib.units import mm

CARD_W = 63 * mm
CARD_H = 88 * mm

COLS = 2
ROWS = 4


def page_size_pts(page) -> tuple[float, float]:
    mb = page.mediabox
    return float(mb[2] - mb[0]), float(mb[3] - mb[1])


def grid_margins(page_width: float, page_height: float, cols: int, rows: int):
    margin_x = (page_width - cols * CARD_W) / (cols + 1)
    margin_y = (page_height - rows * CARD_H) / (rows + 1)
    return margin_x, margin_y


def pick_layout(page_width: float, page_height: float) -> tuple[int, int]:
    mx, my = grid_margins(page_width, page_height, COLS, ROWS)
    if mx >= 0 and my >= 0:
        return COLS, ROWS
    return 1, 1


def iter_card_placements(page_width: float, page_height: float, cols: int, rows: int):
    if cols == 1 and rows == 1:
        x = (page_width - CARD_W) / 2
        y = (page_height - CARD_H) / 2
        yield x, y
        return

    margin_x, margin_y = grid_margins(page_width, page_height, cols, rows)
    for r in range(rows):
        for c_idx in range(cols):
            x = margin_x + c_idx * (CARD_W + margin_x)
            y = page_height - (margin_y + (r + 1) * CARD_H + r * margin_y)
            yield x, y


def _is_image_xobject(page, xobject_name) -> bool:
    r = page.resources
    if r is None or Name("/XObject") not in r:
        return False
    xo = r[Name("/XObject")]
    if xobject_name not in xo:
        return False
    return xo[xobject_name].get(Name("/Subtype")) == Name("/Image")


def _unit_square_bbox(M: Matrix) -> tuple[float, float, float, float]:
    xs, ys = [], []
    for pt in ((0.0, 0.0), (1.0, 0.0), (0.0, 1.0), (1.0, 1.0)):
        x, y = M.transform(pt)
        xs.append(x)
        ys.append(y)
    return min(xs), min(ys), max(xs), max(ys)


def _rect_looks_like_card(w: float, h: float) -> bool:
    if w < 80 or h < 100:
        return False
    expected_ratio = CARD_W / CARD_H
    ratio = w / h
    if abs(ratio - expected_ratio) / expected_ratio > 0.4:
        return False
    if w < 0.55 * CARD_W or h < 0.55 * CARD_H:
        return False
    return True


def image_card_placements_from_page(page) -> list[tuple[float, float, float, float, Name]]:
    """Card image paint instances: (x, y, w, h) PDF pts, bottom-left, plus XObject name."""
    out: list[tuple[float, float, float, float, Name]] = []
    ctm = Matrix.identity()
    stack: list[Matrix] = []

    for op in pikepdf.parse_content_stream(page):
        name = op.operator
        if name == Operator("q"):
            stack.append(ctm)
        elif name == Operator("Q"):
            ctm = stack.pop()
        elif name == Operator("cm"):
            a, b, c, d, e, f = (float(x) for x in op.operands)
            ctm = ctm @ Matrix(a, b, c, d, e, f)
        elif name == Operator("Do"):
            xo_name = op.operands[0]
            if not _is_image_xobject(page, xo_name):
                continue
            xmin, ymin, xmax, ymax = _unit_square_bbox(ctm)
            w, h = xmax - xmin, ymax - ymin
            if _rect_looks_like_card(w, h):
                out.append((xmin, ymin, w, h, xo_name))

    out.sort(key=lambda t: (-(t[1] + t[3]), t[0]))
    return out


def image_card_rects_from_page(page) -> list[tuple[float, float, float, float]]:
    return [(x, y, w, h) for x, y, w, h, _ in image_card_placements_from_page(page)]


def fallback_card_rects(
    page_width: float, page_height: float, cols: int, rows: int
) -> list[tuple[float, float, float, float]]:
    return [
        (x, y, CARD_W, CARD_H)
        for x, y in iter_card_placements(page_width, page_height, cols, rows)
    ]
