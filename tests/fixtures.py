from __future__ import annotations

import json
import shutil
from pathlib import Path

from PIL import Image, ImageDraw
from reportlab.pdfgen import canvas

from local_stamp_app.engine import sha256_file


PROJECT_DIR = Path(__file__).resolve().parents[1]
SELLER_NAME = "Example Seller Co., Ltd."
BUYER_NAME = "Example Buyer Co., Ltd."


def _make_seal(path: Path, color: tuple[int, int, int, int]) -> None:
    image = Image.new("RGBA", (240, 240), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    draw.ellipse((10, 10, 230, 230), outline=color, width=8)
    draw.ellipse((28, 28, 212, 212), outline=color, width=3)
    draw.text((83, 108), "TEST", fill=color)
    image.save(path, "PNG")


def create_fixture_app(app_dir: Path) -> None:
    config_dir = app_dir / "config"
    stamps_dir = app_dir / "stamps"
    config_dir.mkdir(parents=True)
    stamps_dir.mkdir(parents=True)

    seller_seal = stamps_dir / "seller.png"
    buyer_seal = stamps_dir / "buyer.png"
    _make_seal(seller_seal, (220, 0, 0, 255))
    _make_seal(buyer_seal, (0, 60, 180, 255))

    companies = {
        "companies": [
            {
                "id": "seller",
                "name": SELLER_NAME,
                "aliases": [],
                "stamp_path": "stamps/seller.png",
                "stamp_sha256": sha256_file(seller_seal),
            },
            {
                "id": "buyer",
                "name": BUYER_NAME,
                "aliases": [],
                "stamp_path": "stamps/buyer.png",
                "stamp_sha256": sha256_file(buyer_seal),
            },
        ]
    }
    (config_dir / "companies.json").write_text(
        json.dumps(companies, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    shutil.copy2(
        PROJECT_DIR / "config" / "templates.example.json",
        config_dir / "templates.json",
    )


def make_pdf(path: Path, document_type: str) -> None:
    pdf = canvas.Canvas(str(path), pagesize=(595.25, 841.85))
    pdf.setFont("Helvetica", 10)
    if document_type == "contract":
        pdf.drawString(40, 810, "CONTRACT Contract Sellers Buyers")
        pdf.setFont("Helvetica", 7)
        pdf.drawString(70, 765, SELLER_NAME)
        pdf.drawString(70, 715, BUYER_NAME)
    else:
        pdf.drawString(40, 810, "INVOICE Invoice Sellers: Buyers")
        pdf.setFont("Helvetica", 7)
        pdf.drawString(110, 730, SELLER_NAME)
        pdf.drawString(110, 680, BUYER_NAME)
    pdf.showPage()
    pdf.save()
