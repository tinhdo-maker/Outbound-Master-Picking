"""Tạo icon cho Master Pick Monitor (assets/icon.png + assets/icon.ico). Chạy: py assets/make_icon.py"""
from pathlib import Path
from PIL import Image, ImageDraw

OUT = Path(__file__).resolve().parent
S = 1024  # vẽ lớn rồi thu nhỏ cho mượt


def gradient(size, top, bottom):
    img = Image.new("RGB", (size, size))
    px = img.load()
    for y in range(size):
        t = y / (size - 1)
        c = tuple(int(top[i] + (bottom[i] - top[i]) * t) for i in range(3))
        for x in range(size):
            px[x, y] = c
    return img


def build():
    bg = gradient(S, (0x2A, 0x48, 0x8F), (0x0C, 0x16, 0x38))
    mask = Image.new("L", (S, S), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, S - 1, S - 1), radius=int(S * 0.22), fill=255)
    icon = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    icon.paste(bg, (0, 0), mask)

    d = ImageDraw.Draw(icon)
    m, gap = int(S * 0.19), int(S * 0.045)
    tile = (S - 2 * m - 2 * gap) // 3
    sky = [(0x6C, 0xAB, 0xDD), (0x8C, 0xC0, 0xE9), (0x56, 0x95, 0xCB)]
    green, red, white = (0x2F, 0xBF, 0x71), (0xE5, 0x48, 0x4D), (0xFF, 0xFF, 0xFF)
    colors = [[sky[0], sky[1], green], [sky[2], white, sky[0]], [red, sky[1], sky[2]]]
    for r in range(3):
        for c in range(3):
            x0 = m + c * (tile + gap)
            y0 = m + r * (tile + gap)
            d.rounded_rectangle((x0, y0, x0 + tile, y0 + tile), radius=int(tile * 0.22), fill=colors[r][c])
    # chấm "vị trí pick" ở ô trung tâm
    cx = m + (tile + gap) + tile // 2
    cy = m + (tile + gap) + tile // 2
    rad = int(tile * 0.26)
    d.ellipse((cx - rad, cy - rad, cx + rad, cy + rad), fill=(0x1C, 0x2C, 0x5B))
    d.ellipse((cx - rad // 2, cy - rad // 2, cx + rad // 2, cy + rad // 2), fill=(0x6C, 0xAB, 0xDD))
    return icon


if __name__ == "__main__":
    big = build()
    big.resize((256, 256), Image.LANCZOS).save(OUT / "icon.png")
    sizes = [16, 24, 32, 48, 64, 128, 256]
    big.save(OUT / "icon.ico", sizes=[(s, s) for s in sizes])
    print("OK:", OUT / "icon.png", OUT / "icon.ico")
