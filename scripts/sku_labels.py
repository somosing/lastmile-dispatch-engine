"""Write printable Code 39 shelf labels for the bundled grocery catalogue."""

import csv
from html import escape
from importlib.resources import files

# Each symbol has nine alternating bars and spaces, three of them wide.
PATTERNS = dict(
    zip(
        "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ-*",
        (
            0x034,
            0x121,
            0x061,
            0x160,
            0x031,
            0x130,
            0x070,
            0x025,
            0x124,
            0x064,
            0x109,
            0x049,
            0x148,
            0x019,
            0x118,
            0x058,
            0x00D,
            0x10C,
            0x04C,
            0x01C,
            0x103,
            0x043,
            0x142,
            0x013,
            0x112,
            0x052,
            0x007,
            0x106,
            0x046,
            0x016,
            0x181,
            0x0C1,
            0x1C0,
            0x091,
            0x190,
            0x0D0,
            0x085,
            0x094,
        ),
        strict=True,
    )
)


def barcode(sku):
    if not sku or "*" in sku or not set(sku) <= PATTERNS.keys():
        raise ValueError("Unsupported Code 39 SKU")
    bars = []
    x = 12
    for char in f"*{sku}*":
        for i in range(9):
            width = 3 if PATTERNS[char] & (256 >> i) else 1
            if i % 2 == 0:
                bars.append(f'<rect x="{x}" width="{width}" height="28"/>')
            x += width
        x += 1
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {x + 11} 28">'
        '<rect width="100%" height="100%" fill="white"/>' + "".join(bars) + "</svg>"
    )


def main():
    print("""<!doctype html><meta charset="utf-8"><title>LastMile • SKU</title>
    <style>@page{size:A4;margin:10mm}body{margin:0;font:10pt sans-serif}
    article{display:inline-block;width:62mm;height:33mm;text-align:center;
    vertical-align:top;break-inside:avoid;border:1px dashed #bbb;box-sizing:border-box}
    svg{display:block;width:52mm;margin:2mm auto}small{display:block}</style>""")
    with files("dispatch_engine").joinpath("groceries.csv").open(encoding="utf-8") as f:
        for p in csv.DictReader(f):
            print(
                f"<article>{barcode(p['sku'])}<b>{escape(p['sku'])}</b> {escape(p['name'])}"
                f"<small>{escape(p['pack'])}</small></article>"
            )


if __name__ == "__main__":
    main()
