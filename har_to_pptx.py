"""
HAR -> PowerPoint slide extractor.

Usage:
  - Drag a .har file onto this script in Explorer, or
  - Double-click this script (a file picker will open), or
  - python har_to_pptx.py "path\\to\\file.har"
"""

import base64
import json
import sys
from pathlib import Path

from PIL import Image
from pptx import Presentation
from pptx.util import Emu

MIN_IMAGE_BYTES = 20_000  # skip icons/logos; real slides are much larger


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
        content = entry.get("response", {}).get("content", {})
        mime = content.get("mimeType", "")
        if not mime.startswith("image/"):
            continue
        if content.get("encoding") != "base64":
            continue
        text = content.get("text")
        if not text:
            continue
        # Strip query string so the same image at different quality params deduplicates
        dedup_key = url.split("?")[0]
        if dedup_key not in best:
            order.append(dedup_key)
            best[dedup_key] = {"text": "", "mime": mime}
        if len(text) > len(best[dedup_key]["text"]):
            best[dedup_key] = {"text": text, "mime": mime}

    out_dir.mkdir(parents=True, exist_ok=True)
    saved: list[Path] = []
    idx = 0
    skipped = 0
    for dedup_key in order:
        rec = best[dedup_key]
        try:
            data = base64.b64decode(rec["text"])
        except Exception:
            skipped += 1
            continue
        if len(data) < MIN_IMAGE_BYTES:
            skipped += 1
            continue
        idx += 1
        mime = rec["mime"]
        raw_ext = mime.split("/")[-1].split(";")[0].strip()
        ext = f".{raw_ext}" if raw_ext else ".png"
        out_path = out_dir / f"slide_{idx:02d}{ext}"
        out_path.write_bytes(data)
        saved.append(out_path)

    if skipped:
        print(f"  (skipped {skipped} small or undecodable images)")
    return saved


PPTX_NATIVE = {".jpg", ".jpeg", ".png", ".gif", ".bmp", ".tiff", ".tif"}


def to_pptx_compatible(img_path: Path) -> Path:
    """Convert formats unsupported by pptx (e.g. webp) to PNG."""
    if img_path.suffix.lower() in PPTX_NATIVE:
        return img_path
    png_path = img_path.with_suffix(".png")
    with Image.open(img_path) as im:
        im.save(png_path, "PNG")
    return png_path


def build_pptx(image_paths: list[Path], pptx_path: Path) -> None:
    image_paths = [to_pptx_compatible(p) for p in image_paths]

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
