import atexit
import io
import json
import os
import sys
import time
import uuid

import requests
from PIL import Image, ImageDraw

URL = "https://api.typesafe.ai/v1/systemone"
API_KEY_ENV = "TYPESAFE_API_KEY"
MODEL = "jev-1.14.0"
ROUND1_SLICES = 10
ROUND1_OVERLAP = 0.5
ROUND2_SLICES = 3
ROUND2_OVERLAP = 0.25
NOUL_THRESHOLD = 0.61
MAX_ATTEMPTS = 2
MIN_SIDE = 280
MAX_SIDE = 1568
HERE = os.path.dirname(os.path.abspath(__file__))
WALL = os.path.join(HERE, "wall.png")
LOGO = os.path.join(HERE, "logo.png")
ANSWER = os.path.join(HERE, "answer.png")
JEV_CALLS = [0]
atexit.register(lambda: print(f"total jev calls: {JEV_CALLS[0]}", flush=True))


def fit_limits(img):
    w, h = img.size
    scale = min(1.0, MAX_SIDE / w, MAX_SIDE / h)
    scale = max(scale, MIN_SIDE / w, MIN_SIDE / h)
    scale = min(scale, MAX_SIDE / w, MAX_SIDE / h)
    if scale != 1.0:
        img = img.resize((max(1, round(w * scale)), max(1, round(h * scale))), Image.LANCZOS)
    w, h = img.size
    if w < MIN_SIDE or h < MIN_SIDE:
        canvas = Image.new("RGB", (max(w, MIN_SIDE), max(h, MIN_SIDE)), (255, 255, 255))
        canvas.paste(img, ((canvas.width - w) // 2, (canvas.height - h) // 2))
        img = canvas
    return img


def png_bytes(img):
    buf = io.BytesIO()
    fit_limits(img.convert("RGB")).save(buf, format="PNG")
    return buf.getvalue()


def make_slices(wall, region, n, overlap, axis):
    x0, y0, x1, y1 = region
    length = (x1 - x0) if axis == "vertical" else (y1 - y0)
    size = round(length / (1 + (n - 1) * (1 - overlap)))
    step = (length - size) / (n - 1)
    slices = []
    for i in range(n):
        start = round(i * step)
        end = min(start + size, length)
        if axis == "vertical":
            box = (x0 + start, y0, x0 + end, y1)
        else:
            box = (x0, y0 + start, x1, y0 + end)
        slices.append({"name": f"slice{i + 1}", "box": box, "img": wall.crop(box)})
    return slices


def placeholder(name):
    return f"{uuid.uuid4().hex[:8]}-{name}"


def call(request, parts):
    headers = {
        "Authorization": f"Bearer {os.environ[API_KEY_ENV]}",
        "TypeSafe-Danger-Zone-Images": "true",
    }
    files = [("request", (None, json.dumps(request), "application/json"))]
    files += [(name, (f"{name}.png", data, "image/png")) for name, data in parts.items()]
    for attempt in range(1, MAX_ATTEMPTS + 1):
        JEV_CALLS[0] += 1
        print(f"jev call #{JEV_CALLS[0]}, attempt {attempt}: sending {sum(len(d) for d in parts.values())} image bytes", flush=True)
        try:
            resp = requests.post(URL, headers=headers, files=files, timeout=120)
        except requests.RequestException as e:
            print(f"attempt {attempt}: {e}", flush=True)
            continue
        print(f"attempt {attempt}: HTTP {resp.status_code}", flush=True)
        print(resp.text, flush=True)
        if resp.status_code == 200:
            return resp.json()
        if 400 <= resp.status_code < 500 and resp.status_code != 429:
            sys.exit(f"client error {resp.status_code}, not retrying")
        time.sleep(min(2 ** attempt, 10))
    sys.exit(f"no 200 response after {MAX_ATTEMPTS} attempts")


def choice_stack(title, state_name, state_bytes, logo_bytes, slices):
    state_ph = placeholder(state_name)
    logo_ph = placeholder("logo")
    assets = {
        state_ph: {"type": "image", "part": state_name},
        logo_ph: {"type": "image", "part": "logo"},
    }
    parts = {state_name: state_bytes, "logo": logo_bytes}
    criteria = {}
    for s in slices:
        ph = placeholder(s["name"])
        assets[ph] = {"type": "image", "part": s["name"]}
        parts[s["name"]] = png_bytes(s["img"])
        criteria[s["name"]] = ph
    request = {
        "model": MODEL,
        "state": {state_name: state_ph},
        "assets": assets,
        "questions": {
            "slice": {
                "type": "choice",
                "instructions": f"which slice of `{state_name}` contains {logo_ph}",
                "criteria": criteria,
            }
        },
    }
    print(f"=== {title} ===")
    probabilities = call(request, parts)["answers"]["slice"]["probabilities"]
    order = {s["name"]: i for i, s in enumerate(slices)}
    stack = sorted(slices, key=lambda s: (probabilities.get(s["name"], 0.0), -order[s["name"]]))
    print("stack (top first): " + ", ".join(f"{s['name']}={probabilities.get(s['name'], 0.0)}" for s in reversed(stack)))
    return stack


def find_box(title, selected, logo_bytes):
    slice_ph = placeholder("slice")
    logo_ph = placeholder("logo")
    request = {
        "model": MODEL,
        "state": {"slice": slice_ph},
        "assets": {
            slice_ph: {"type": "image", "part": "slice"},
            logo_ph: {"type": "image", "part": "logo"},
        },
        "questions": {
            "find-box-logo": {"type": "box", "instructions": f"the logo in `slice` that matches this logo: {logo_ph}"}
        },
    }
    print(f"=== {title} ===")
    edges = call(request, {"slice": png_bytes(selected["img"]), "logo": logo_bytes})["answers"]["find-box-logo"]["box"]
    x0, y0, x1, y1 = selected["box"]
    sw, sh = x1 - x0, y1 - y0
    left = x0 + round(edges["left"] * sw)
    top = y0 + round(edges["top"] * sh)
    right = max(left + 1, x0 + round(edges["right"] * sw))
    bottom = max(top + 1, y0 + round(edges["bottom"] * sh))
    box = (left, top, min(right, x1), min(bottom, y1))
    print(f"slice offset ({x0}, {y0}) size {sw}x{sh} -> wall box {box}")
    return box


def validate(title, crop, logo_bytes):
    crop_ph = placeholder("crop")
    logo_ph = placeholder("logo")
    request = {
        "model": MODEL,
        "state": {"crop": crop_ph, "logo": logo_ph},
        "assets": {
            crop_ph: {"type": "image", "part": "crop"},
            logo_ph: {"type": "image", "part": "logo"},
        },
        "questions": {
            "contains-logo": {"type": "noul", "instructions": "does `crop` contain `logo`"}
        },
    }
    print(f"=== {title} ===")
    noul = call(request, {"crop": png_bytes(crop), "logo": logo_bytes})["answers"]["contains-logo"]["noul"]
    print(f"noul {noul} (threshold > {NOUL_THRESHOLD})")
    return noul


def main():
    wall = Image.open(WALL).convert("RGB")
    wall_bytes = png_bytes(wall)
    logo_bytes = png_bytes(Image.open(LOGO))

    round1 = make_slices(wall, (0, 0, wall.width, wall.height), ROUND1_SLICES, ROUND1_OVERLAP, "vertical")
    stack_a = choice_stack("round 1: choice (vertical slices)", "wall", wall_bytes, logo_bytes, round1)

    while stack_a:
        s1 = stack_a.pop()
        print(f"--- (A) popped round 1 {s1['name']} region {s1['box']}, {len(stack_a)} left")
        round2 = make_slices(wall, s1["box"], ROUND2_SLICES, ROUND2_OVERLAP, "horizontal")
        stack_b = choice_stack(f"round 2: choice (horizontal slices of {s1['name']})", "slice", png_bytes(s1["img"]), logo_bytes, round2)

        while stack_b:
            s2 = stack_b.pop()
            print(f"--- (B) popped round 2 {s1['name']}/{s2['name']} region {s2['box']}, {len(stack_b)} left")
            box = find_box(f"round 3: box in {s1['name']}/{s2['name']}", s2, logo_bytes)
            noul = validate(f"validation: {s1['name']}/{s2['name']} box {box}", wall.crop(box), logo_bytes)
            if noul > NOUL_THRESHOLD:
                if os.path.exists(ANSWER):
                    os.remove(ANSWER)
                ImageDraw.Draw(wall).rectangle(box, outline=(0, 255, 0), width=max(3, wall.width // 300))
                wall.save(ANSWER)
                print(f"saved {ANSWER}")
                return

    sys.exit("logo not found")


if __name__ == "__main__":
    main()
