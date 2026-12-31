# /// script
# requires-python = ">=3.10"
# dependencies = ["pillow", "numpy", "opencv-python-headless"]
# ///
"""Make the files for the demo: a drawn speaker with masks, two cards and some logos. No camera footage or Mac needed.

usage: uv run make_demo.py demo
       uv run ../skills/cutout-video-effects/scripts/cutout_fx.py demo/scenes.json demo/out.mp4
"""
import json
import math
import os
import subprocess
import sys

from PIL import Image, ImageDraw

W, H, FPS, FRAMES = 1080, 1920, 30, 150
out = sys.argv[1] if len(sys.argv) > 1 else "demo"
os.makedirs(f"{out}/masks", exist_ok=True)
os.makedirs(f"{out}/frames", exist_ok=True)


def speaker(d, n, mask=False):
    sway = 14 * math.sin(n / 14)
    x, y = 540 + sway, 860 + 5 * math.sin(n / 9)
    c = lambda colour: 255 if mask else colour
    d.ellipse((x - 265, y - 330, x + 265, y + 330), fill=c((58, 42, 66)))
    d.rounded_rectangle((x - 265, y, x + 265, y + 520), 120, fill=c((58, 42, 66)))
    d.rounded_rectangle((540 - 470 + sway / 2, 1390, 540 + 470 + sway / 2, 2300), 260, fill=c((242, 122, 94)))
    d.rounded_rectangle((x - 80, y + 200, x + 80, y + 590), 70, fill=c((226, 170, 140)))
    d.ellipse((x - 195, y - 235, x + 195, y + 285), fill=c((244, 194, 164)))
    if mask:
        return
    d.pieslice((x - 215, y - 290, x + 215, y + 130), 180, 360, fill=(58, 42, 66))
    for side in (-1, 1):
        shut = n % 75 < 4
        d.ellipse((x + side * 78 - 17, y + (18 if shut else 2), x + side * 78 + 17, y + (26 if shut else 42)), fill=(40, 30, 45))
    talk = 14 + 24 * abs(math.sin(n / 2.6))
    d.ellipse((x - 48, y + 150 - talk, x + 48, y + 150 + talk), fill=(150, 50, 60))


for n in range(1, FRAMES + 1):
    room = Image.new("RGB", (W, H), (170, 196, 190))
    d = ImageDraw.Draw(room)
    d.rectangle((0, 1500, W, H), fill=(140, 110, 90))
    d.rectangle((90, 240, 430, 700), fill=(225, 236, 240))
    speaker(d, n)
    room.save(f"{out}/frames/{n:04d}.jpg", quality=95)
    mask = Image.new("L", (W, H), 0)
    speaker(ImageDraw.Draw(mask), n, mask=True)
    mask.save(f"{out}/masks/{n:04d}.png")
subprocess.run(["ffmpeg", "-v", "error", "-y", "-framerate", str(FPS), "-i", f"{out}/frames/%04d.jpg", "-crf", "14",
                "-pix_fmt", "yuv420p", f"{out}/take.mp4"], check=True)


def card(name, height, colours):
    im = Image.new("RGBA", (W, height * W // 696), (0, 0, 0, 0))
    k = W / 696
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((0, 0, im.width - 1, im.height - 1), 28 * k, fill="white")
    for i, colour in enumerate(colours):
        y = 60 + i * 128
        d.rounded_rectangle((50 * k, y * k, 126 * k, (y + 76) * k), 20 * k, fill=colour)
        d.rounded_rectangle((160 * k, (y + 10) * k, (560 - 50 * (i % 3)) * k, (y + 32) * k), 11 * k, fill=(60, 60, 75))
        d.rounded_rectangle((160 * k, (y + 48) * k, (430 + 40 * (i % 2)) * k, (y + 64) * k), 8 * k, fill=(205, 207, 218))
    im.save(f"{out}/{name}.png")


PALETTE = [(242, 122, 94), (98, 110, 232), (72, 187, 152), (246, 190, 72), (190, 110, 214), (70, 170, 226)]
card("card-a", 700, PALETTE[:5])
card("card-b", 572, [PALETTE[2]] * 4)
for i, colour in enumerate(PALETTE):
    im = Image.new("RGBA", (480, 480), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((0, 0, 479, 479), 108, fill=colour)
    d.regular_polygon((240, 240, 130), 3 + i, fill="white")
    im.save(f"{out}/logo-{i + 1}.png")
im = Image.new("RGBA", (480, 480), (0, 0, 0, 0))
d = ImageDraw.Draw(im)
d.rounded_rectangle((0, 0, 479, 479), 108, fill="white")
d.ellipse((110, 110, 370, 370), fill=(20, 20, 26))
im.save(f"{out}/product.png")

talk = {"show": "speaker", "take": "take.mp4", "masks": "masks"}
json.dump([
    {**talk, "dur": 1.2},
    {"show": "card", "image": "card-a.png", "dur": 1.3},
    {"show": "card", "image": "card-b.png", "dur": 1.2},
    {**talk, "dur": 1.2, "new_point": True},
    {"show": "logos", "images": [f"logo-{i}.png" for i in (1, 2, 3, 4)], "dur": 1.3},
    {**talk, "dur": 1.1},
    {"show": "reveal", "images": [f"logo-{i}.png" for i in range(1, 7)], "logo": "product.png", "at": 1.0, "dur": 2.4},
], open(f"{out}/scenes.json", "w"), indent=2)
