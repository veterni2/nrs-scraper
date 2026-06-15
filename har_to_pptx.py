"""
HAR -> PowerPoint slide extractor.

Usage:
  - Drag a .har file onto this script in Explorer, or
  - Double-click this script (a file picker will open), or
  - python har_to_pptx.py "path\\to\\file.har"
"""

import base64
import json
import re
import sys
from pathlib import Path

from PIL import Image
from pptx import Presentation
from pptx.util import Emu

SLIDE_URL_PATTERN = re.compile(r"/slide/([0-9a-f-]+)/image")


def pick_har_file() -> Path | None:
    import tkinter as tk
    from tkinter import filedialog

    root = tk.Tk()
    root.withdraw()
    path = filedialog.askopenfilename(
        title="Select a HAR file",
        filetypes=[("HAR files", "*.har"), ("All files", "*.*")],
    )
    root.destroy()
    return Path(path) if path else None


def extract_images(har_path: Path, out_dir: Path) -> list[Path]:
    with har_path.open("r", encoding="utf-8") as f:
        har = json.load(f)

    order: list[str] = []
    best: dict[str, dict] = {}

    for entry in har["log"]["entries"]:
        url = entry["request"]["url"]
        m = SLIDE_URL_PATTERN.search(url)
        if not m:
            continue
        slide_id = m.group(1)
        if slide_id not in best:
            order.append(slide_id)
            best[slide_id] = {"text": "", "mime": "image/png"}

        if "thumb=true" in url:
            continue
        content = entry.get("response", {}).get("content", {})
        text = content.get("text")
        if not text:
            continue
        if len(text) > len(best[slide_id]["text"]):
            best[slide_id] = {"text": text, "mime": content.get("mimeType", "image/png")}

    out_dir.mkdir(parents=True, exist_ok=True)
    saved: list[Path] = []
    for idx, slide_id in enumerate(order, 1):
        rec = best[slide_id]
        if not rec["text"]:
            print(f"  warn: slide #{idx:02d} ({slide_id[:8]}) had no full-size image in HAR — skipping")
            continue
        ext = ".jpg" if "jpeg" in rec["mime"] else ".png"
        try:
            data = base64.b64decode(rec["text"])
        except Exception as e:
            print(f"  skip {slide_id[:8]}: base64 decode failed ({e})")
            continue
        out_path = out_dir / f"slide_{idx:02d}{ext}"
        out_path.write_bytes(data)
        saved.append(out_path)

    return saved


def build_pptx(image_paths: list[Path], pptx_path: Path) -> None:
    with Image.open(image_paths[0]) as im:
        px_w, px_h = im.size

    slide_width = Emu(12192000)
    slide_height = Emu(int(slide_width * (px_h / px_w)))

    prs = Presentation()
    prs.slide_width = slide_width
    prs.slide_height = slide_height
    blank_layout = prs.slide_layouts[6]

    for img in image_paths:
        slide = prs.slides.add_slide(blank_layout)
        slide.shapes.add_picture(str(img), 0, 0, width=slide_width, height=slide_height)

    prs.save(str(pptx_path))


def main() -> int:
    if len(sys.argv) >= 2:
        har_path = Path(sys.argv[1])
        interactive = False
    else:
        picked = pick_har_file()
        if not picked:
            print("No file selected.")
            return 1
        har_path = picked
        interactive = True

    if not har_path.exists():
        print(f"File not found: {har_path}")
        if interactive:
            input("Press Enter to close...")
        return 1

    print(f"Reading: {har_path}")
    images_dir = har_path.with_suffix("")
    images_dir = images_dir.parent / (images_dir.name + "_slides")
    images = extract_images(har_path, images_dir)

    if not images:
        print("No slide images found in this HAR.")
        if interactive:
            input("Press Enter to close...")
        return 1

    print(f"Extracted {len(images)} unique slides -> {images_dir}")

    pptx_path = har_path.with_suffix(".pptx")
    build_pptx(images, pptx_path)
    print(f"Saved PowerPoint: {pptx_path}")

    if interactive:
        input("Press Enter to close...")
    return 0


if __name__ == "__main__":
    sys.exit(main())
