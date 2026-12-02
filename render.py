#!/usr/bin/env python3
"""
Render a TikTok slide pair from topics/<slug>.json.

    python3 render.py <slug>

Writes posts/<slug>/1.jpg (title card), 2.jpg (infographic) and caption.txt.
Needs a Chromium-based browser (Chrome, Chromium, Edge, or Playwright's
Chromium) and Pillow. All fonts, emoji and flags are local files in assets/,
so rendering needs no network access.
"""
import glob
import json
import os
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.abspath(__file__))


def find_browser():
    if os.environ.get("CHROME"):
        return os.environ["CHROME"]
    for name in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "chrome", "msedge"):
        p = shutil.which(name)
        if p:
            return p
    candidates = [
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    ]
    candidates += sorted(glob.glob(os.path.expanduser("~/.cache/ms-playwright/chromium-*/chrome-linux*/chrome")), reverse=True)
    candidates += sorted(glob.glob(os.path.expanduser("~/.cache/ms-playwright/chromium_headless_shell-*/chrome-*/headless_shell")), reverse=True)
    for c in candidates:
        if os.path.exists(c):
            return c
    sys.exit(
        "No Chromium-based browser found. Install one, e.g.\n"
        "  pip install playwright && python3 -m playwright install --with-deps chromium\n"
        "or  apt-get install -y chromium   (or set CHROME=/path/to/chrome)"
    )


def to_jpg(png, jpg):
    try:
        from PIL import Image
    except ImportError:
        subprocess.check_call([sys.executable, "-m", "pip", "install", "-q", "pillow"])
        from PIL import Image
    Image.open(png).convert("RGB").save(jpg, "JPEG", quality=95)


def render(template, data_json, config_json, out_jpg, size=(1080, 1440)):
    with open(os.path.join(ROOT, "templates", f"{template}.html"), encoding="utf-8") as f:
        html = f.read()
    html = html.replace("/*DATA*/", f"window.DATA = {data_json};\nwindow.CONFIG = {config_json};")
    # Written next to the templates so relative ../assets/ paths resolve
    page = os.path.join(ROOT, "templates", f"_build_{template}.html")
    with open(page, "w", encoding="utf-8") as f:
        f.write(html)
    png = os.path.join(tempfile.gettempdir(), f"rw_{template}.png")
    if os.path.exists(png):
        os.remove(png)
    profile = tempfile.mkdtemp(prefix="rw-chrome-")
    args = [
        find_browser(), "--headless=new", "--disable-gpu", "--hide-scrollbars",
        "--no-sandbox", "--force-device-scale-factor=1", "--allow-file-access-from-files",
        f"--user-data-dir={profile}", f"--window-size={size[0]},{size[1]}",
        "--virtual-time-budget=8000", f"--screenshot={png}",
        "file://" + page.replace("\\", "/") if os.name != "nt" else "file:///" + page.replace("\\", "/"),
    ]
    subprocess.run(args, check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=120)
    os.remove(page)
    shutil.rmtree(profile, ignore_errors=True)
    if not os.path.exists(png):
        sys.exit(f"Browser did not produce a screenshot for {template}")
    to_jpg(png, out_jpg)


def main():
    if len(sys.argv) != 2:
        sys.exit("usage: python3 render.py <topic-slug>")
    slug = sys.argv[1]
    with open(os.path.join(ROOT, "config.json"), encoding="utf-8") as f:
        config_json = f.read()
    config = json.loads(config_json)
    with open(os.path.join(ROOT, "topics", f"{slug}.json"), encoding="utf-8") as f:
        data_json = f.read()
    data = json.loads(data_json)

    # Catch missing flags before rendering
    if data.get("badge") == "flag":
        missing = [it["code"] for it in data["items"]
                   if not os.path.exists(os.path.join(ROOT, "assets", "flags", it["code"].lower() + ".png"))]
        if missing:
            sys.exit(f"No flag image for codes: {missing} (see assets/flags/codes.json)")

    out = os.path.join(ROOT, "posts", slug)
    os.makedirs(out, exist_ok=True)
    render("title", data_json, config_json, os.path.join(out, "1.jpg"))
    render("chart", data_json, config_json, os.path.join(out, "2.jpg"))

    tags = []
    # Topic-specific tags first so they're visible before TikTok's "more" cut-off, then the viral set
    for t in data.get("extra_hashtags", []) + config.get("hashtags", []):
        if t and t not in tags:
            tags.append(t)
    caption = f"{data['caption']}\n\nSource: {data['source']}\n\n{' '.join(tags)}"
    with open(os.path.join(out, "caption.txt"), "w", encoding="utf-8") as f:
        f.write(caption)
    print(f"Rendered posts/{slug}/1.jpg, 2.jpg, caption.txt")


if __name__ == "__main__":
    main()
