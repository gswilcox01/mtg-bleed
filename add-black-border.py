import pikepdf
from reportlab.pdfgen import canvas
from reportlab.lib.units import mm
from io import BytesIO
from pathlib import Path

from bleed_common import (
    fallback_card_rects,
    image_card_rects_from_page,
    page_size_pts,
    pick_layout,
)

IN_DIR = Path("in")
OUT_DIR = Path("out")

BLEED = 1.75 * mm
GUIDE = 0.25 * mm


def create_overlay(
    page_width: float, page_height: float, card_rects: list[tuple[float, float, float, float]]
):
    packet = BytesIO()
    c = canvas.Canvas(packet, pagesize=(page_width, page_height))

    for x, y, cw, ch in card_rects:
        c.setFillColorRGB(0.08, 0.08, 0.08)
        c.rect(
            x - BLEED,
            y - BLEED,
            cw + 2 * BLEED,
            ch + 2 * BLEED,
            stroke=0,
            fill=1,
        )

        c.setFillColorRGB(1, 1, 1)
        size = GUIDE
        c.rect(x - BLEED - size, y - BLEED - size, size, size, stroke=0, fill=1)
        c.rect(x + cw + BLEED, y - BLEED - size, size, size, stroke=0, fill=1)
        c.rect(x - BLEED - size, y + ch + BLEED, size, size, stroke=0, fill=1)
        c.rect(x + cw + BLEED, y + ch + BLEED, size, size, stroke=0, fill=1)

    c.save()
    packet.seek(0)
    return pikepdf.open(packet)


def process_pdf(in_path: Path, out_path: Path) -> None:
    with pikepdf.open(in_path) as pdf:
        for page in pdf.pages:
            width, height = page_size_pts(page)
            card_rects = image_card_rects_from_page(page)
            if not card_rects:
                cols, rows = pick_layout(width, height)
                card_rects = fallback_card_rects(width, height, cols, rows)
            overlay = create_overlay(width, height, card_rects)
            page.add_underlay(overlay.pages[0])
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
