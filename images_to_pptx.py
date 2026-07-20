"""
Images -> PowerPoint.

Turns a folder of slide images into a .pptx, one image per slide, sorted by
filename (so slide_01.jpg, slide_02.jpg, ... come out in order).

Usage:
  - Drag a FOLDER of images onto this script in Explorer, or
  - Double-click and pick a folder, or
  - python images_to_pptx.py "path\\to\\folder"

Pairs with dealroadshow_download.js: run that in the browser console to save
the slides, then drop the Downloads folder (or a folder you moved them into)
onto this script.
"""

import sys
from pathlib import Path

from PIL import Image
from pptx import Presentation
from pptx.util import Emu

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".gif", ".bmp", ".tiff", ".tif", ".webp"}
PPTX_NATIVE = {".jpg", ".jpeg", ".png", ".gif", ".bmp", ".tiff", ".tif"}


def pick_folder() -> Path | None:
    import tkinter as tk
    from tkinter import filedialog

    root = tk.Tk()
    root.withdraw()
    path = filedialog.askdirectory(title="Select a folder of slide images")
    root.destroy()
    return Path(path) if path else None


def find_images(folder: Path) -> list[Path]:
    imgs = [p for p in folder.iterdir() if p.suffix.lower() in IMAGE_EXTS]
    # Natural-ish sort: zero-padded names (slide_01) sort correctly as strings.
    return sorted(imgs, key=lambda p: p.name.lower())


def to_pptx_compatible(img_path: Path, work_dir: Path) -> Path:
    """Convert formats unsupported by pptx (e.g. webp) to PNG."""
    if img_path.suffix.lower() in PPTX_NATIVE:
        return img_path
    png_path = work_dir / (img_path.stem + ".png")
    with Image.open(img_path) as im:
        im.convert("RGB").save(png_path, "PNG")
    return png_path


def build_pptx(image_paths: list[Path], pptx_path: Path) -> None:
    prepared = [to_pptx_compatible(p, pptx_path.parent) for p in image_paths]

    with Image.open(prepared[0]) as im:
        px_w, px_h = im.size

    slide_width = Emu(12192000)
    slide_height = Emu(int(slide_width * (px_h / px_w)))

    prs = Presentation()
    prs.slide_width = slide_width
    prs.slide_height = slide_height
    blank_layout = prs.slide_layouts[6]

    for img in prepared:
        slide = prs.slides.add_slide(blank_layout)
        slide.shapes.add_picture(str(img), 0, 0, width=slide_width, height=slide_height)

    prs.save(str(pptx_path))


def main() -> int:
    if len(sys.argv) >= 2:
        folder = Path(sys.argv[1])
        interactive = False
    else:
        picked = pick_folder()
        if not picked:
            print("No folder selected.")
            return 1
        folder = picked
        interactive = True

    if not folder.is_dir():
        print(f"Not a folder: {folder}")
        if interactive:
            input("Press Enter to close...")
        return 1

    images = find_images(folder)
    if not images:
        print(f"No images found in {folder}")
        if interactive:
            input("Press Enter to close...")
        return 1

    print(f"Found {len(images)} images in {folder}")
    for p in images:
        print(f"  {p.name}")

    pptx_path = folder / f"{folder.name}.pptx"
    build_pptx(images, pptx_path)
    print(f"Saved PowerPoint: {pptx_path}")

    if interactive:
        input("Press Enter to close...")
    return 0


if __name__ == "__main__":
    sys.exit(main())
