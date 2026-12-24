"""Draws the TB TECH app icon (assets/tbtech.ico for Windows, assets/tbtech.png for the browser / shortcuts).  python scripts/make_icon.py
Original artwork: a violet-to-pink rounded square, a white lung pair and an orange heartbeat line."""
from pathlib import Path
from PIL import Image, ImageDraw, ImageFilter
S = 1024
OUT = Path(__file__).resolve().parent.parent / "assets"


def gradient(size, top, bottom):
    im = Image.new("RGB", (size, size)); px = im.load()
    for y in range(size):
        t = y / (size - 1); c = tuple(round(top[i] + (bottom[i] - top[i]) * t) for i in range(3))
        for x in range(size): px[x, y] = c
    return im


def build():
    bg = gradient(S, (139, 47, 255), (255, 47, 166)).convert("RGBA")
    mask = Image.new("L", (S, S), 0); ImageDraw.Draw(mask).rounded_rectangle((0, 0, S - 1, S - 1), radius=230, fill=255)
    icon = Image.new("RGBA", (S, S), (0, 0, 0, 0)); icon.paste(bg, (0, 0), mask)
    d = ImageDraw.Draw(icon)
    hl = Image.new("RGBA", (S, S), (0, 0, 0, 0)); ImageDraw.Draw(hl).ellipse((-150, -150, 640, 640), fill=(255, 255, 255, 30))   # soft highlight (blended, not pasted)
    icon = Image.alpha_composite(icon, Image.composite(hl, Image.new("RGBA", (S, S), (0, 0, 0, 0)), mask))
    lung = Image.new("RGBA", (S, S), (0, 0, 0, 0)); ld = ImageDraw.Draw(lung)
    w = (255, 255, 255, 255)
    ld.rounded_rectangle((482, 190, 542, 520), radius=30, fill=w)                                  # windpipe
    ld.line((512, 500, 360, 590), fill=w, width=44); ld.line((512, 500, 664, 590), fill=w, width=44)  # bronchi
    ld.rounded_rectangle((196, 300, 480, 790), radius=150, fill=w)                                 # left lung
    ld.rounded_rectangle((544, 300, 828, 790), radius=150, fill=w)                                 # right lung
    sh = lung.filter(ImageFilter.GaussianBlur(14)); shadow = Image.new("RGBA", (S, S), (60, 10, 120, 0)); shadow.putalpha(sh.split()[3].point(lambda a: int(a * .35)))
    icon.alpha_composite(shadow, (0, 14)); icon.alpha_composite(lung)
    pts = [(120, 600), (330, 600), (385, 520), (440, 700), (505, 430), (570, 640), (620, 600), (904, 600)]   # heartbeat across the lungs
    ImageDraw.Draw(icon).line(pts, fill=(255, 138, 43, 255), width=46, joint="curve")
    for p in (pts[0], pts[-1]): ImageDraw.Draw(icon).ellipse((p[0] - 23, p[1] - 23, p[0] + 23, p[1] + 23), fill=(255, 138, 43, 255))
    return icon


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True); im = build()
    im.resize((512, 512), Image.LANCZOS).save(OUT / "tbtech.png")
    im.save(OUT / "tbtech.ico", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    print("wrote", OUT / "tbtech.ico", OUT / "tbtech.png")
