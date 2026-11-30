#!/usr/bin/env python3
"""OCR a PDF that has NO text layer with Apple Vision (macOS only), page by page.

Built 2026-11-30 for the 财政部文告 compendium PDFs: 5 of the 28 issues published
2024-2026 (2024 第7/8/11期, 2025 第10/11期) are Founder PDFGenerator output with every
glyph drawn as a vector outline, so PyMuPDF returns 0 characters and there are no
fonts to recover. The droplet has no OCR engine; tesseract chi_sim (on the Mac) read
the issue's own 目录 as `财会 【202$] 24 时`, while Vision read `财会〔2025〕24号`, so
the OCR runs here and the TEXT (not the PDF) is shipped to the droplet, where
`python3 -m crawlers.mof --gazette-split --text-dir DIR` reads it in place of the
(empty) text layer. Rows built from it carry `text=ocr_vision` in `relation`.

Output format = what crawlers/mof_gazette.py expects from a text layer: one
`<<<PAGE i>>>` marker per PDF page, then the page's lines in Vision's reading order
(full-width blocks, then left column, then right column). Observations that are
CONSECUTIVE in that order and share a baseline are joined with a space, so a TOC
entry's 文号 and its page number land on one line.

Usage (Mac):
    swiftc -O -o /tmp/vision_ocr scripts/rnd/ocr/vision_ocr.swift
    python3 scripts/rnd/ocr/ocr_pdf_vision.py --bin /tmp/vision_ocr --out DIR a.pdf b.pdf
Each PDF writes DIR/<pdf stem>.ocr.txt. Needs PyMuPDF.
"""
import argparse
import subprocess
import sys
import tempfile
from pathlib import Path


def join_rows(rows: list[tuple[float, float, float, float, str]]) -> list[str]:
    """Join consecutive observations on the same baseline into one line."""
    lines: list[str] = []
    prev = None
    for x, y, w, h, t in rows:
        if prev is not None:
            px, py, pw, ph, _ = prev
            same_row = abs(y - py) < 0.6 * max(h, ph) and x > px
            if same_row:
                lines[-1] = lines[-1] + " " + t
                prev = (x, y, w, h, t)
                continue
        lines.append(t)
        prev = (x, y, w, h, t)
    return lines


def ocr_pdf(pdf: Path, binary: str, dpi: int = 300) -> str:
    import pymupdf

    out = []
    with pymupdf.open(pdf) as doc, tempfile.TemporaryDirectory() as td:
        for i, page in enumerate(doc):
            png = Path(td) / f"p{i:03d}.png"
            page.get_pixmap(dpi=dpi).save(str(png))
            res = subprocess.run([binary, str(png)], capture_output=True, text=True, check=True)
            rows = []
            for ln in res.stdout.splitlines():
                if ln.startswith("<<<END"):
                    continue
                parts = ln.split("\t", 4)
                if len(parts) != 5:
                    continue
                x, y, w, h = (float(p) for p in parts[:4])
                rows.append((x, y, w, h, parts[4]))
            out.append(f"<<<PAGE {i}>>>")
            out.extend(join_rows(rows))
            print(f"  {pdf.name} page {i + 1}/{doc.page_count}: {len(rows)} lines", file=sys.stderr, flush=True)
    return "\n".join(out) + "\n"


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--bin", required=True, help="compiled vision_ocr binary")
    ap.add_argument("--out", required=True, help="output directory")
    ap.add_argument("--dpi", type=int, default=300)
    ap.add_argument("pdfs", nargs="+")
    args = ap.parse_args()
    outdir = Path(args.out)
    outdir.mkdir(parents=True, exist_ok=True)
    for p in args.pdfs:
        pdf = Path(p)
        text = ocr_pdf(pdf, args.bin, args.dpi)
        dest = outdir / f"{pdf.stem}.ocr.txt"
        dest.write_text(text, encoding="utf-8")
        print(f"wrote {dest} ({len(text)} chars)", file=sys.stderr)


if __name__ == "__main__":
    main()
