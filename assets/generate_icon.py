"""
Generate a clean application icon in pure Python standard library without external dependencies.
"""

import struct
from pathlib import Path

def create_ico(file_path: Path):
    width = 32
    height = 32
    # Icon directory header
    # 2 bytes reserved (0), 2 bytes type (1=ICO), 2 bytes count (1 image)
    ico_header = struct.pack("<HHH", 0, 1, 1)

    # Bitmap header (BITMAPINFOHEADER)
    bi_size = 40
    bi_width = width
    bi_height = height * 2  # Height in BMP for ICO includes mask
    bi_planes = 1
    bi_bit_count = 32
    bi_compression = 0
    bi_size_image = width * height * 4
    bi_x_pels_per_meter = 0
    bi_y_pels_per_meter = 0
    bi_clr_used = 0
    bi_clr_important = 0

    bmp_header = struct.pack(
        "<IIIHHIIIIII",
        bi_size,
        bi_width,
        bi_height,
        bi_planes,
        bi_bit_count,
        bi_compression,
        bi_size_image,
        bi_x_pels_per_meter,
        bi_y_pels_per_meter,
        bi_clr_used,
        bi_clr_important
    )

    # Pixel data (32x32 RGBA, bottom-up)
    # Draw a stylish database cylinder icon with blue / cyan tones
    pixels = bytearray()
    for y in range(height):  # 0 is bottom, 31 is top
        for x in range(width):
            # Distance from center
            cx = x - 16
            cy = y - 16
            
            # Database cylinder shape
            in_cylinder = (abs(cx) <= 12 and 4 <= y <= 27)
            top_cap = (cx*cx / 144.0 + (y - 25)*(y - 25) / 16.0 <= 1.0)
            bottom_cap = (cx*cx / 144.0 + (y - 6)*(y - 6) / 16.0 <= 1.0)
            middle_ring = (cx*cx / 144.0 + (y - 15)*(y - 15) / 16.0 <= 1.0)

            if top_cap:
                # Top ellipse - bright oracle/docker cyan
                b, g, r, a = (240, 180, 40, 255)
            elif middle_ring or bottom_cap or in_cylinder:
                # Cylinder body - deep blue gradient
                b = int(210 - abs(cx) * 5)
                g = int(120 - abs(cx) * 3)
                r = int(30 + y * 2)
                a = 255
            else:
                # Transparent background
                b, g, r, a = (0, 0, 0, 0)

            pixels.extend([b, g, r, a])

    # AND mask (1 bit per pixel, 32x32 = 128 bytes, all 0 for 32-bit RGBA)
    and_mask = bytearray(128)

    img_data = bmp_header + pixels + and_mask
    img_size = len(img_data)
    img_offset = 6 + 16  # header (6) + 1 entry (16) = 22

    # Directory entry
    ico_entry = struct.pack(
        "<BBBBHHII",
        width,
        height,
        0,  # color count
        0,  # reserved
        1,  # color planes
        32, # bits per pixel
        img_size,
        img_offset
    )

    file_path.parent.mkdir(parents=True, exist_ok=True)
    with open(file_path, "wb") as f:
        f.write(ico_header)
        f.write(ico_entry)
        f.write(img_data)

if __name__ == "__main__":
    out_ico = Path(__file__).resolve().parent.parent / "assets" / "icon.ico"
    create_ico(out_ico)
    print(f"Created icon at {out_ico}")
