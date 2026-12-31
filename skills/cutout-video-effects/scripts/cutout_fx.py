# /// script
# requires-python = ">=3.10"
# dependencies = ["opencv-python-headless", "numpy"]
# ///
"""Render cut-out video effects from a scene list.

usage: uv run cutout_fx.py scenes.json out.mp4

Writes out.mp4 (picture only), out-cues.csv (which sound goes where) and out-work/ (cached frames, masks and cut-outs).
The scene list is described in ../SKILL.md.
"""
import csv
import glob
import hashlib
import json
import math
import os
import shutil
import subprocess
import sys
from concurrent.futures import ProcessPoolExecutor

import cv2
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
WIDTH, HEIGHT, FPS = 1080, 1920, 30
WORKERS = min(6, os.cpu_count() or 1)

# Movement. Lengths in frames, distances in pixels.
DROP_FRAMES, RISE_FRAMES, PUSH_FRAMES = 10, 12, 12
CARD_DELAY, CARD_FRAMES = 2, 8
POP_FRAMES, POP_STAGGER, POP_DELAY = 6, 2, 3
DIM_FRAMES = 8
FALL, SLIDE = 1500, 900
SHUTTER = 0.5  # motion blur, as a share of the distance moved in one frame

# Look.
OUTLINE = 17
CENTRE = (540, 890)
LOGO_SIZE = 240
LOGO_SPOTS = {
    1: [(540, 890)],
    2: [(402, 890), (678, 890)],
    3: [(540, 740), (402, 1016), (678, 1016)],
    4: [(402, 740), (678, 740), (402, 1016), (678, 1016)],
}
ORBIT, ORBIT_LOGO, REVEAL_LOGO = 270, 130, 230
COLLAPSE_FRAMES, BURST_FRAMES, RING_FRAMES = 6, 10, 14
LINE_COLOUR = (120, 125, 235)

# Sounds: name, volume (linear), start relative to the movement in seconds.
SWIPE = ("Menu swipe", 0.20, 0.10)
POPUP = ("Popup (cute)", 0.16, 0.10)
NEW_POINT = ("Whoosh (blow)", 0.14, -0.07)
REVEAL = ("Whoosh (deep)", 0.20, 0.0)


def clamp(x):
    return min(max(x, 0.0), 1.0)


def drop(i):
    """Speaker falling out of frame: slow, then fast."""
    return FALL * clamp(i / DROP_FRAMES) ** 2.2


def rise(i, frames=RISE_FRAMES):
    """Distance still to travel upwards: fast, then slow."""
    return FALL * (1 - clamp(i / frames)) ** 3


def push(i):
    """Both screens moving left: slow, fast, slow."""
    return SLIDE * (1 - math.cos(math.pi * clamp(i / PUSH_FRAMES))) / 2


def pop(i):
    """Size of a logo: from 0 to slightly too big to 1."""
    p = clamp(i / POP_FRAMES)
    return 1 + 2.7 * (p - 1) ** 3 + 1.7 * (p - 1) ** 2 if p > 0 else 0.0


def blur_length(move, i):
    return abs(move(i + 0.5) - move(i - 0.5)) * SHUTTER


# --- pictures ---------------------------------------------------------------

def load_rgba(path):
    im = cv2.imread(path, cv2.IMREAD_UNCHANGED)
    if im is None:
        sys.exit(f"cannot read picture: {path}")
    if im.ndim == 2:
        im = cv2.cvtColor(im, cv2.COLOR_GRAY2BGR)
    return cv2.cvtColor(im, cv2.COLOR_BGRA2RGBA if im.shape[2] == 4 else cv2.COLOR_BGR2RGBA)


def place(im, width, x, y, top=False):
    """Full-frame layer with the picture `width` wide, centred on x and on y (or with its top edge at y)."""
    layer = np.zeros((HEIGHT, WIDTH, 4), np.uint8)
    w = round(width)
    if w < 1:
        return layer
    h = max(1, round(im.shape[0] * width / im.shape[1]))
    im = cv2.resize(im, (w, h), interpolation=cv2.INTER_AREA if w < im.shape[1] else cv2.INTER_CUBIC)
    left, up = round(x - w / 2), round(y if top else y - h / 2)
    x0, x1, y0, y1 = max(0, left), min(WIDTH, left + w), max(0, up), min(HEIGHT, up + h)
    if x0 < x1 and y0 < y1:
        layer[y0:y1, x0:x1] = im[y0 - up:y1 - up, x0 - left:x1 - left]
    return layer


def lay(frame, layer, dx=0.0, dy=0.0, blur_x=0.0, blur_y=0.0, opacity=1.0):
    """Draw a layer on the frame, moved by dx, dy and blurred along its movement."""
    p = layer.astype(np.float32) / 255
    p[..., :3] *= p[..., 3:]
    size = (max(1, int(blur_x)), max(1, int(blur_y)))
    if size != (1, 1):
        p = cv2.blur(p, size, borderType=cv2.BORDER_CONSTANT)
    if dx or dy:
        p = cv2.warpAffine(p, np.float32([[1, 0, dx], [0, 1, dy]]), (WIDTH, HEIGHT))
    p *= opacity
    frame *= 1 - p[..., 3:]
    frame += p[..., :3] * 255


# --- cut-out ----------------------------------------------------------------

def ellipse(r):
    return cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * r + 1, 2 * r + 1))


def signed_distance(shape):
    return cv2.distanceTransform(shape, cv2.DIST_L2, 5) - cv2.distanceTransform(1 - shape, cv2.DIST_L2, 5)


def cut_out(picture, masks, matrix):
    """Speaker on a transparent layer with a smooth white outline. `masks` are the masks of the neighbouring frames."""
    warp = lambda im, how: cv2.warpAffine(im, matrix, (WIDTH, HEIGHT), flags=how, borderMode=cv2.BORDER_REPLICATE)
    image = cv2.cvtColor(warp(picture, cv2.INTER_CUBIC), cv2.COLOR_BGR2RGB).astype(np.float32)
    mask = np.median(np.stack([warp(m, cv2.INTER_LINEAR) for m in masks]), 0)  # steadies a flickering edge

    raw = (mask > 110).astype(np.uint8)
    count, labels, stats, _ = cv2.connectedComponentsWithStats(raw)
    if count == 1:
        return np.zeros((HEIGHT, WIDTH, 4), np.uint8)
    raw = (labels == 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))).astype(np.uint8)

    pad = 80  # room for the smoothing at the frame edge
    shape = cv2.copyMakeBorder(raw, pad, pad, pad, pad, cv2.BORDER_REPLICATE)
    shape = cv2.morphologyEx(shape, cv2.MORPH_CLOSE, ellipse(34))
    shape = cv2.morphologyEx(shape, cv2.MORPH_OPEN, ellipse(16))
    count, labels, stats, _ = cv2.connectedComponentsWithStats(1 - shape)
    for j in range(1, count):
        if stats[j, cv2.CC_STAT_AREA] < 14000:  # small holes
            shape[labels == j] = 1
    if shape.min() == shape.max():
        distance = np.full((HEIGHT, WIDTH), 1e3 if shape.max() else -1e3, np.float32)
        smooth = shape[pad:-pad, pad:-pad]
    else:
        smooth = (cv2.GaussianBlur(signed_distance(shape), (0, 0), 13) > 3).astype(np.uint8)
        distance = cv2.GaussianBlur(signed_distance(smooth), (0, 0), 1.2)[pad:-pad, pad:-pad]
        smooth = smooth[pad:-pad, pad:-pad]

    # Where smoothing filled a notch, continue the nearest colour of the speaker so the room does not show.
    inner = cv2.erode(raw, ellipse(4))
    if inner.any() and ((smooth > 0) & (inner == 0)).any():
        _, nearest = cv2.distanceTransformWithLabels(1 - inner, cv2.DIST_L2, 5, labelType=cv2.DIST_LABEL_PIXEL)
        ys, xs = np.where(inner > 0)
        colours = np.zeros((nearest.max() + 1, 3), np.float32)
        colours[nearest[ys, xs]] = image[ys, xs]
        extended = cv2.GaussianBlur(colours[nearest], (0, 0), 2)
        keep = np.clip(cv2.GaussianBlur(inner.astype(np.float32), (0, 0), 2) * 2 - 1, 0, 1)[..., None]
        image = image * keep + extended * (1 - keep)

    inside = np.clip(distance + 0.5, 0, 1)[..., None]
    alpha = np.clip(distance + OUTLINE + 0.5, 0, 1)[..., None]
    out = np.concatenate([np.clip(image, 0, 255) * inside + 255 * (1 - inside), alpha * 255], 2)
    return out.clip(0, 255).astype(np.uint8)


def cut_frame(job):
    folder, n, total, matrix = job
    out = f"{folder}/cut/{n:04d}.png"
    if os.path.exists(out):
        return
    near = [min(total, max(1, n + d)) for d in (-2, -1, 0, 1, 2)]
    masks = [cv2.imread(f"{folder}/masks/{m:04d}.png", cv2.IMREAD_GRAYSCALE) for m in near]
    layer = cut_out(cv2.imread(f"{folder}/frames/{n:04d}.jpg"), masks, matrix)
    cv2.imwrite(out + ".part.png", cv2.cvtColor(layer, cv2.COLOR_RGBA2BGRA))
    os.replace(out + ".part.png", out)


def prepare_speaker(scene, index, work):
    """Frames, masks and cut-outs of one speaker scene. Cached until the scene or the take changes."""
    settings = [scene.get(k) for k in ("take", "from", "masks", "scale", "face", "to")] + [scene["frames"], os.path.getmtime(scene["take"])]
    folder = f"{work}/{hashlib.sha1(json.dumps(settings).encode()).hexdigest()[:12]}"
    scene["folder"] = folder
    for name in ("frames", "masks", "cut"):
        os.makedirs(f"{folder}/{name}", exist_ok=True)
    wanted = scene["frames"] + DROP_FRAMES  # the drop keeps playing the take
    if not glob.glob(f"{folder}/frames/*.jpg"):
        fit = f"fps={FPS},scale={WIDTH}:{HEIGHT}:force_original_aspect_ratio=increase,crop={WIDTH}:{HEIGHT}"
        subprocess.run(["ffmpeg", "-v", "error", "-ss", str(scene.get("from", 0)), "-i", scene["take"], "-frames:v", str(wanted),
                        "-vf", fit, "-q:v", "2", f"{folder}/frames/%04d.jpg"], check=True)
    total = len(glob.glob(f"{folder}/frames/*.jpg"))
    if total < scene["frames"]:
        sys.exit(f"scene {index + 1}: the take has {total / FPS:.1f} s left, {scene['dur']} s needed")
    if scene.get("masks"):
        for n in range(1, total + 1):
            mask = cv2.imread(f"{scene['masks']}/{n:04d}.png", cv2.IMREAD_GRAYSCALE)
            if mask is None:
                sys.exit(f"scene {index + 1}: missing mask {scene['masks']}/{n:04d}.png ({total} needed)")
            cv2.imwrite(f"{folder}/masks/{n:04d}.png", cv2.resize(mask, (WIDTH, HEIGHT)))
    else:
        tool = f"{work}/person-mask"
        if not os.path.exists(tool):
            subprocess.run(["swiftc", "-O", f"{HERE}/person-mask.swift", "-o", tool], check=True)
        subprocess.run([tool, f"{folder}/frames", f"{folder}/masks"], check=True)
    scale, face = scene.get("scale", 1), scene.get("face", [WIDTH / 2, HEIGHT / 2])
    to = scene.get("to", face)
    matrix = np.float32([[scale, 0, to[0] - face[0] * scale], [0, scale, to[1] - face[1] * scale]])
    with ProcessPoolExecutor(WORKERS) as pool:
        list(pool.map(cut_frame, [(folder, n, total, matrix) for n in range(1, total + 1)]))
    scene["total"] = total


# --- scenes -----------------------------------------------------------------

def draw_reveal(frame, scene, i, move):
    """Logos circle, collapse into the centre, and fly back out around the product logo."""
    t = i - round(scene.get("at", scene["dur"] / 2) * FPS)
    if t < 0:
        radius = ORBIT
    elif t < COLLAPSE_FRAMES:
        radius = ORBIT * (1 - (t / COLLAPSE_FRAMES) ** 2)
    else:
        radius = ORBIT * (1 - (1 - clamp((t - COLLAPSE_FRAMES) / BURST_FRAMES)) ** 3)
    after = t - COLLAPSE_FRAMES
    spots = []
    for j in range(len(scene["pictures"])):
        angle = 2 * math.pi * j / len(scene["pictures"]) - math.pi / 2 + i * 0.012
        spots.append((CENTRE[0] + radius * math.cos(angle), CENTRE[1] + radius * math.sin(angle)))
    if after >= 0:
        art = np.zeros((HEIGHT, WIDTH, 4), np.uint8)
        art[..., :3] = LINE_COLOUR
        alpha = np.zeros((HEIGHT, WIDTH), np.uint8)
        for x, y in spots:
            cv2.line(alpha, CENTRE, (round(x), round(y)), 255, 6, cv2.LINE_AA)
        art[..., 3] = alpha
        lay(frame, art, opacity=clamp((after - 4) / 6), **move)
        if after < RING_FRAMES:
            p = after / RING_FRAMES
            ring = np.full((HEIGHT, WIDTH, 4), 255, np.uint8)
            alpha = np.zeros((HEIGHT, WIDTH), np.uint8)
            cv2.circle(alpha, CENTRE, round(100 + 260 * (1 - (1 - p) ** 2)), 255, 8, cv2.LINE_AA)
            ring[..., 3] = alpha
            lay(frame, ring, opacity=1 - p, **move)
    for j, (picture, (x, y)) in enumerate(zip(scene["pictures"], spots)):
        size = pop(i - POP_DELAY - j) if t < 0 else 1.0
        lay(frame, place(picture, ORBIT_LOGO * size * (0.6 + 0.4 * radius / ORBIT), x, y), **move)
    if after >= 0:
        lay(frame, place(scene["logo_picture"], REVEAL_LOGO * pop(after + 2), *CENTRE), **move)


def draw(frame, scene, i, **move):
    """One scene at its own frame i."""
    if scene["show"] == "speaker":
        n = min(max(i, 0) + 1, scene["total"])
        lay(frame, cv2.cvtColor(cv2.imread(f"{scene['folder']}/cut/{n:04d}.png", cv2.IMREAD_UNCHANGED), cv2.COLOR_BGRA2RGBA), **move)
    elif scene["show"] == "card":
        lay(frame, scene["layer"], **move)
    elif scene["show"] == "reveal":
        draw_reveal(frame, scene, i, move)
    else:
        for j, (picture, spot) in enumerate(zip(scene["pictures"], LOGO_SPOTS[len(scene["pictures"])])):
            size = pop(i - POP_DELAY - POP_STAGGER * j)
            if size > 0:
                lay(frame, place(picture, LOGO_SIZE * size, *spot), **move)


def transition(before, scene):
    if before is None:
        return None
    if before["show"] == "speaker":
        return "drop" if scene["show"] != "speaker" else "cut"
    return "rise" if scene["show"] == "speaker" else "push"


SCENES, OUT = [], ""


def start_worker(scenes, out):
    global SCENES, OUT
    SCENES, OUT = scenes, out
    cv2.setNumThreads(1)


def render_frame(f):
    index = max(n for n, s in enumerate(SCENES) if s["start"] <= f)
    scene, before = SCENES[index], SCENES[index - 1] if index else None
    i, how = f - scene["start"], transition(before, scene)
    frame = np.zeros((HEIGHT, WIDTH, 3), np.float32)
    # After a push the new screen is already complete, so its logos do not pop again.
    ready = 99 if how == "push" and scene["show"] == "logos" else 0
    if how == "drop" and i <= DROP_FRAMES:
        large = scene["show"] == "card" and not scene.get("small")
        if not large:  # small things appear behind the speaker, so they never cover the face
            draw(frame, scene, i, opacity=clamp((i - 1) / 5) if scene["show"] == "card" else 1.0)
        draw(frame, before, before["frames"] + i, dy=drop(i), blur_y=blur_length(drop, i))
        if large and i >= CARD_DELAY:
            fly = lambda x: rise(x - CARD_DELAY, CARD_FRAMES)
            draw(frame, scene, i, dy=fly(i), blur_y=blur_length(fly, i))
    elif how == "rise" and i < RISE_FRAMES:
        draw(frame, before, before["frames"] + i, opacity=1 - clamp(i / DIM_FRAMES))
        draw(frame, scene, i, dy=rise(i), blur_y=blur_length(rise, i))
    elif how == "push" and i < PUSH_FRAMES:
        old = before["frames"] + i + (99 if before["show"] == "logos" else 0)
        draw(frame, before, old, dx=-push(i), blur_x=blur_length(push, i))
        draw(frame, scene, i + ready, dx=SLIDE - push(i), blur_x=blur_length(push, i))
    else:
        draw(frame, scene, i + ready)
    cv2.imwrite(f"{OUT}/{f:05d}.jpg", cv2.cvtColor(frame.clip(0, 255).astype(np.uint8), cv2.COLOR_RGB2BGR), [cv2.IMWRITE_JPEG_QUALITY, 95])


def sounds(scenes):
    """One cue per event: (seconds, sound, volume, effect)."""
    cues = []
    for before, scene in zip([None] + scenes, scenes):
        start, how = scene["start"] / FPS, transition(before, scene)
        sound = None
        if how == "drop" and scene["show"] != "reveal":
            sound = POPUP if scene["show"] == "logos" or scene.get("small") else SWIPE
        elif how == "push":
            sound = SWIPE
        elif how == "rise" and scene.get("new_point"):
            sound = NEW_POINT
        if sound:
            cues.append((round(start + sound[2], 2), sound[0], sound[1], how))
        if scene["show"] == "reveal":
            cues.append((round(start + scene.get("at", scene["dur"] / 2) + REVEAL[2], 2), REVEAL[0], REVEAL[1], "reveal"))
    return sorted(cues)


# --- main -------------------------------------------------------------------

def read_scenes(path):
    with open(path) as f:
        scenes = json.load(f)
    base = os.path.dirname(os.path.abspath(path))
    needs = {"speaker": ["take"], "card": ["image"], "logos": ["images"], "reveal": ["images", "logo"]}

    def find(name):
        full = os.path.join(base, os.path.expanduser(name))
        if not os.path.exists(full):
            sys.exit(f"not found: {full}")
        return full

    start = 0
    for n, s in enumerate(scenes, 1):
        if s.get("show") not in needs:
            sys.exit(f"scene {n}: \"show\" must be one of {', '.join(needs)}")
        missing = [k for k in needs[s["show"]] + ["dur"] if k not in s]
        if missing:
            sys.exit(f"scene {n}: missing {', '.join(missing)}")
        if s["show"] == "logos" and len(s["images"]) not in LOGO_SPOTS:
            sys.exit(f"scene {n}: logos takes 1 to {max(LOGO_SPOTS)} images")
        for key in ("take", "image", "logo", "masks"):
            if key in s:
                s[key] = find(s[key])
        s["images"] = [find(p) for p in s.get("images", [])]
        s["start"], s["frames"] = start, round(s["dur"] * FPS)
        if s["frames"] < RISE_FRAMES:
            sys.exit(f"scene {n}: at least {RISE_FRAMES / FPS} s, so its transition can finish")
        start += s["frames"]
    return scenes, start


def main():
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    spec, out = sys.argv[1], os.path.abspath(sys.argv[2])
    scenes, total = read_scenes(spec)
    if not shutil.which("ffmpeg"):
        sys.exit("ffmpeg is needed: https://ffmpeg.org/download.html")
    if not shutil.which("swiftc") and any(s["show"] == "speaker" and "masks" not in s for s in scenes):
        sys.exit("Automatic masks need macOS with the Xcode command line tools (xcode-select --install).\n"
                 "On other systems give each speaker scene a \"masks\" folder. See SKILL.md.")
    stem = os.path.splitext(out)[0]
    work, frames = f"{stem}-work", f"{stem}-work/out"
    shutil.rmtree(frames, ignore_errors=True)
    os.makedirs(frames)
    for n, s in enumerate(scenes):
        if s["show"] == "speaker":
            prepare_speaker(s, n, work)
        elif s["show"] == "card":
            s["layer"] = place(load_rgba(s["image"]), s.get("width", 696), WIDTH / 2, s.get("y", 532), top=True)
        else:
            s["pictures"] = [load_rgba(p) for p in s["images"]]
            if s["show"] == "reveal":
                s["logo_picture"] = load_rgba(s["logo"])
    with ProcessPoolExecutor(WORKERS, initializer=start_worker, initargs=(scenes, frames)) as pool:
        list(pool.map(render_frame, range(total), chunksize=4))
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-framerate", str(FPS), "-i", f"{frames}/%05d.jpg",
                    "-c:v", "libx264", "-crf", "16", "-pix_fmt", "yuv420p", "-movflags", "+faststart", out], check=True)
    cues = sounds(scenes)
    with open(f"{stem}-cues.csv", "w", newline="") as f:
        table = csv.writer(f)
        table.writerow(["seconds", "sound", "volume", "effect"])
        table.writerows(cues)
    print(f"{out}: {total / FPS:.1f} s, {len(cues)} sound cues")


if __name__ == "__main__":
    main()
