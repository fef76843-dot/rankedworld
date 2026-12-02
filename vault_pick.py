#!/usr/bin/env python3
"""
Sound vault helper (private repo fef76843-dot/loopify-sounds, folder sounds/).

    python3 vault_pick.py pick          -> JSON {file, key, song} for the next track, or {file: null}
    python3 vault_pick.py mark <key>    -> records one use of <key> today (call only after a successful post)

Rules: every track is used exactly 3 times in total, never twice on the same day (Pacific time).
Least-used tracks go first. Usage is stored in videos/sounds_used.json; Shazam song names are cached
in videos/song_names.json (fallback: the file name).
"""
import asyncio
import datetime
import glob
import json
import os
import random
import re
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
USED = os.path.join(ROOT, "videos", "sounds_used.json")
NAMES = os.path.join(ROOT, "videos", "song_names.json")
EXTS = (".mp3", ".m4a", ".wav", ".ogg", ".aac")
MAX_USES = 3


def load(p):
    return json.load(open(p, encoding="utf-8")) if os.path.exists(p) else {}


def save(p, d):
    with open(p, "w", encoding="utf-8") as f:
        json.dump(d, f, indent=1, ensure_ascii=False, sort_keys=True)


def today():
    return (datetime.datetime.utcnow() - datetime.timedelta(hours=8)).date().isoformat()


def vault():
    for pat in ("../loopify-sounds/sounds", "/home/*/loopify-sounds/sounds", "/*/loopify-sounds/sounds",
                "/*/*/loopify-sounds/sounds", "/*/*/*/loopify-sounds/sounds"):
        for c in glob.glob(os.path.join(ROOT, pat) if pat.startswith("..") else pat):
            if os.path.isdir(c):
                return c
    return None


def shazam(path):
    try:
        from shazamio import Shazam
        r = asyncio.run(Shazam().recognize(path))
        t = r.get("track") or {}
        if t.get("title"):
            return f"{t['title']} - {t.get('subtitle', '').strip()}".strip(" -")
    except Exception:
        pass
    return None


def pick():
    v = vault()
    files = sorted(p for p in glob.glob(os.path.join(v, "*")) if p.lower().endswith(EXTS)) if v else []
    used, day = load(USED), today()
    ok = [p for p in files if len(used.get(os.path.basename(p), [])) < MAX_USES
          and day not in used.get(os.path.basename(p), [])]
    if not ok:
        print(json.dumps({"file": None, "reason": "no track left for today" if files else "vault empty/not found"}))
        return
    low = min(len(used.get(os.path.basename(p), [])) for p in ok)
    path = random.choice([p for p in ok if len(used.get(os.path.basename(p), [])) == low])
    key = os.path.basename(path)
    names = load(NAMES)
    if key not in names:
        names[key] = shazam(path) or re.sub(r"(?i)[ _-]*(mp3|m4a|wav|ogg|aac)$", "", os.path.splitext(key)[0]).replace("_", " ").strip()
        save(NAMES, names)
    left = sum(MAX_USES - len(used.get(os.path.basename(p), [])) for p in files)
    print(json.dumps({"file": path, "key": key, "song": names[key], "uses_left_in_vault": left}, ensure_ascii=False))


def mark(key):
    used = load(USED)
    used.setdefault(key, []).append(today())
    save(USED, used)
    print(json.dumps({"key": key, "uses": len(used[key])}))


if __name__ == "__main__":
    if len(sys.argv) >= 2 and sys.argv[1] == "pick":
        pick()
    elif len(sys.argv) >= 3 and sys.argv[1] == "mark":
        mark(sys.argv[2])
    else:
        sys.exit(__doc__)
