import argparse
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
MODEL = "jev-1.16.0"
ROWS = 2
COLS = 10
OVERLAP_PX = 65
MAX_SIDE = 1568
MIN_SIDE = 280
MAX_IMAGE_BYTES = 16 * 1024 * 1024
MAX_BODY_BYTES = 32 * 1024 * 1024
MAX_ATTEMPTS = 2
TOP_N = 2
HERE = os.path.dirname(os.path.abspath(__file__))
WALL = os.path.join(HERE, "wall.png")
LOGO = os.path.join(HERE, "logo.png")
ANSWER = os.path.join(HERE, "answer.png")
CROPS = os.path.join(HERE, "crops")
PRICE_PER_MILLION_INPUT = 0.042
JEV_CALLS = [0]
INPUT_TOKENS = [0]


def report_totals():
    print(f"total jev calls: {JEV_CALLS[0]}", flush=True)
    print(f"total input tokens: {INPUT_TOKENS[0]}", flush=True)
    print(f"total cost: ${INPUT_TOKENS[0] / 1_000_000 * PRICE_PER_MILLION_INPUT:.6f}", flush=True)


atexit.register(report_totals)


def png_bytes(img):
    buf = io.BytesIO()
    img.convert("RGB").save(buf, format="PNG")
    return buf.getvalue()


def scale_to_max(img):
    w, h = img.size
    scale = MAX_SIDE / max(w, h)
    return img.resize((round(w * scale), round(h * scale)), Image.LANCZOS)


def fit_limits(img):
    w, h = img.size
    scale = min(1.0, MAX_SIDE / w, MAX_SIDE / h)
    scale = max(scale, MIN_SIDE / w, MIN_SIDE / h)
    scale = min(scale, MAX_SIDE / w, MAX_SIDE / h)
    if scale != 1.0:
        img = img.resize((max(1, round(w * scale)), max(1, round(h * scale))), Image.LANCZOS)
    return img


def spans(length, n, overlap):
    size = (length + (n - 1) * overlap) / n
    return [(round(i * (size - overlap)), min(length, round(i * (size - overlap) + size))) for i in range(n)]


def make_slices(wall):
    slices = []
    for r, (y0, y1) in enumerate(spans(wall.height, ROWS, OVERLAP_PX), 1):
        for c, (x0, x1) in enumerate(spans(wall.width, COLS, OVERLAP_PX), 1):
            box = (x0, y0, x1, y1)
            slices.append({"name": f"r{r}c{c:02d}", "box": box, "img": scale_to_max(wall.crop(box))})
    return slices


def placeholder(name):
    return f"{uuid.uuid4().hex[:8]}-{name}"


QUESTIONS = {
    "box": "the logo in this image: {ph} that matches `logo`",
    "noul": "does `logo` appear in this image: {ph}",
}


def build_request(kind, slices, logo_bytes, slice_bytes):
    logo_ph = placeholder("logo")
    assets = {logo_ph: {"type": "image", "part": "logo"}}
    parts = {"logo": logo_bytes}
    questions = {}
    for s in slices:
        ph = placeholder(s["name"])
        assets[ph] = {"type": "image", "part": s["name"]}
        parts[s["name"]] = slice_bytes[s["name"]]
        questions[f"{kind}-{s['name']}"] = {"type": kind, "instructions": QUESTIONS[kind].format(ph=ph)}
    request = {"model": MODEL, "state": {"logo": logo_ph}, "assets": assets, "questions": questions}
    return request, parts


def multipart_files(request, parts):
    files = [("request", (None, json.dumps(request), "application/json"))]
    files += [(name, (f"{name}.png", data, "image/png")) for name, data in parts.items()]
    return files


def check_size(request, parts):
    body = requests.Request("POST", URL, files=multipart_files(request, parts)).prepare().body
    total_images = sum(len(d) for d in parts.values())
    text = json.dumps({k: v for k, v in request.items() if k != "assets"})
    expanded = len(text) + sum(len(parts[a["part"]]) * text.count(ph) for ph, a in request["assets"].items())
    largest = max(parts.items(), key=lambda kv: len(kv[1]))
    print(f"images: {len(parts)}, image bytes {total_images}, body bytes {len(body)}, expanded bytes {expanded} (limit {MAX_BODY_BYTES} each), largest {largest[0]} {len(largest[1])} (limit {MAX_IMAGE_BYTES})", flush=True)
    errors = []
    if len(largest[1]) > MAX_IMAGE_BYTES:
        errors.append(f"image {largest[0]} {len(largest[1])} > {MAX_IMAGE_BYTES}")
    for label, size in (("body", len(body)), ("images", total_images), ("expanded", expanded)):
        if size > MAX_BODY_BYTES:
            errors.append(f"{label} {size} > {MAX_BODY_BYTES}")
    if errors:
        sys.exit("request too large: " + ", ".join(errors))


def call(request, parts):
    headers = {
        "Authorization": f"Bearer {os.environ[API_KEY_ENV]}",
        "TypeSafe-Danger-Zone-Images": "true",
        "TypeSafe-Danger-Zone-Long-Context": "true",
    }
    files = multipart_files(request, parts)
    for attempt in range(1, MAX_ATTEMPTS + 1):
        JEV_CALLS[0] += 1
        print(f"jev call #{JEV_CALLS[0]}, attempt {attempt}", flush=True)
        try:
            resp = requests.post(URL, headers=headers, files=files, timeout=600)
        except requests.RequestException as e:
            print(f"attempt {attempt}: {e}", flush=True)
            continue
        print(f"attempt {attempt}: HTTP {resp.status_code}", flush=True)
        print(resp.text, flush=True)
        if resp.status_code == 200:
            data = resp.json()
            INPUT_TOKENS[0] += data.get("usage", {}).get("input_tokens", 0)
            return data
        if 400 <= resp.status_code < 500 and resp.status_code != 429:
            sys.exit(f"client error {resp.status_code}, not retrying")
        time.sleep(min(2 ** attempt, 10))
    sys.exit(f"no 200 response after {MAX_ATTEMPTS} attempts")


def dry_run(slices, logo):
    os.makedirs(CROPS, exist_ok=True)
    logo.save(os.path.join(CROPS, "v2_logo.png"))
    for s in slices:
        s["img"].save(os.path.join(CROPS, f"v2_{s['name']}.png"))
    print(f"dry run: saved logo + {len(slices)} slices to {CROPS} as v2_*.png")


def top_two(slices, answers):
    def score(s):
        box_conf = answers[f"box-{s['name']}"].get("confidence")
        return answers[f"noul-{s['name']}"]["noul"] + (box_conf if box_conf is not None else 0.0)

    for s in slices:
        print(f"{s['name']} region {s['box']}: noul {answers['noul-' + s['name']]['noul']}, box confidence {answers['box-' + s['name']].get('confidence')}, score {score(s):.4f}")
    ranked = sorted(slices, key=score, reverse=True)[:TOP_N]
    print("top 2: " + ", ".join(f"{s['name']}={score(s):.4f}" for s in ranked))
    return ranked


def final_choice(ranked, logo_bytes):
    logo_ph = placeholder("logo")
    assets = {logo_ph: {"type": "image", "part": "logo"}}
    parts = {"logo": logo_bytes}
    criteria = {}
    for s in ranked:
        ph = placeholder(s["name"])
        assets[ph] = {"type": "image", "part": s["name"]}
        parts[s["name"]] = png_bytes(s["img"])
        criteria[s["name"]] = ph
    request = {
        "model": MODEL,
        "state": {"logo": logo_ph},
        "assets": assets,
        "questions": {"slice": {"type": "choice", "instructions": "which slice contains `logo`", "criteria": criteria}},
    }
    print("choice request size:", end=" ")
    check_size(request, parts)
    print("=== choice request: top 2 slices ===", flush=True)
    probabilities = call(request, parts)["answers"]["slice"]["probabilities"]
    best = max(ranked, key=lambda s: probabilities.get(s["name"], 0.0))
    print(f"choice probabilities {probabilities} -> {best['name']}")
    return best


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("-k", "--dry-run", action="store_true", help="skip API calls, save slices to crops/")
    args = parser.parse_args()

    wall = Image.open(WALL).convert("RGB")
    logo = fit_limits(Image.open(LOGO).convert("RGB"))
    slices = make_slices(wall)
    logo_bytes = png_bytes(logo)
    slice_bytes = {s["name"]: png_bytes(s["img"]) for s in slices}
    requests_by_kind = {kind: build_request(kind, slices, logo_bytes, slice_bytes) for kind in QUESTIONS}
    if args.dry_run:
        dry_run(slices, logo)
    for kind, (request, parts) in requests_by_kind.items():
        print(f"{kind} request size:", end=" ")
        check_size(request, parts)
    if args.dry_run:
        return

    answers = {}
    for kind, (request, parts) in requests_by_kind.items():
        print(f"=== {kind} request: {len(request['questions'])} questions ===", flush=True)
        answers.update(call(request, parts)["answers"])
    best = final_choice(top_two(slices, answers), logo_bytes)
    edges = answers[f"box-{best['name']}"]["box"]
    x0, y0, x1, y1 = best["box"]
    sw, sh = x1 - x0, y1 - y0
    box = (
        x0 + round(edges["left"] * sw),
        y0 + round(edges["top"] * sh),
        x0 + round(edges["right"] * sw),
        y0 + round(edges["bottom"] * sh),
    )
    print(f"selected {best['name']} noul {answers['noul-' + best['name']]['noul']} -> slice offset ({x0}, {y0}) size {sw}x{sh} -> wall box {box}")

    if os.path.exists(ANSWER):
        os.remove(ANSWER)
    ImageDraw.Draw(wall).rectangle(box, outline=(0, 255, 0), width=2)
    wall.save(ANSWER)
    print(f"saved {ANSWER}")


if __name__ == "__main__":
    main()
