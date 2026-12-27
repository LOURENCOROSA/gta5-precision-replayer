from __future__ import annotations

import sys
from pathlib import Path

from PIL import Image, ImageDraw


def generate_icon(out_path: Path) -> None:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    size = 256
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    # Rounded dark slate background
    draw.rounded_rectangle((8, 8, 248, 248), radius=44, fill=(20, 22, 26, 255), outline=(59, 130, 246, 255), width=10)

    # Outer precision ring
    draw.ellipse((46, 46, 210, 210), outline=(34, 197, 94, 255), width=12)

    # Crosshair ticks
    tick_color = (59, 130, 246, 255)
    draw.line((128, 22, 128, 62), fill=tick_color, width=10)
    draw.line((128, 194, 128, 234), fill=tick_color, width=10)
    draw.line((22, 128, 62, 128), fill=tick_color, width=10)
    draw.line((194, 128, 234, 128), fill=tick_color, width=10)

    # Center replay triangle
    draw.polygon([(104, 86), (104, 170), (176, 128)], fill=(230, 233, 239, 255))

    sizes = [(16, 16), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)]
    img.save(out_path, format="ICO", sizes=sizes)


if __name__ == "__main__":
    target = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("assets/ephs_icon.ico")
    generate_icon(target)
