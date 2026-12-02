#!/usr/bin/env python3
"""
Pick a random track from the private sound vault (repo fef76843-dot/loopify-sounds, folder sounds/).

    python3 vault_pick.py [vault-dir]

Prints JSON {"file": <path>, "name": <track name>, "start": <seconds>} or {"file": null} when the vault
is empty / not found. A name ending in "@m-ss" (e.g. "Song@0-45.mp3") starts at that time.
Skips the last 5 tracks named in videos/LOG.md when there are enough others.
"""
import glob
import json
import os
import random
import re
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
EXTS = (".mp3", ".m4a", ".wav", ".ogg", ".aac")
MAX_BYTES = 15 * 1024 * 1024


def find_vault():
    if len(sys.argv) > 1:
        return sys.argv[1]
    for base in (os.path.dirname(ROOT), os.path.expanduser("~"), "/home/user", "/workspace", "/repos", "/"):
        for cand in glob.glob(os.path.join(base, "**", "loopify-sounds", "sounds"), recursive=False) + \
                    glob.glob(os.path.join(base, "loopify-sounds", "sounds")) + \
                    glob.glob(os.path.join(base, "*", "loopify-sounds", "sounds")):
            if os.path.isdir(cand):
                return cand
    return None


def main():
    vault = find_vault()
    if not vault or not os.path.isdir(vault):
        print(json.dumps({"file": None, "reason": "vault not found"}))
        return
    tracks = [p for p in glob.glob(os.path.join(vault, "*"))
              if p.lower().endswith(EXTS) and os.path.getsize(p) <= MAX_BYTES]
    if not tracks:
        print(json.dumps({"file": None, "reason": "vault empty"}))
        return
    recent = []
    log = os.path.join(ROOT, "videos", "LOG.md")
    if os.path.exists(log):
        with open(log, encoding="utf-8") as f:
            recent = re.findall(r"♪ ([^|/]+?) *[|/]", f.read())[-5:]
    names = {p: os.path.splitext(os.path.basename(p))[0] for p in tracks}
    fresh = [p for p in tracks if names[p].split("@")[0].strip() not in recent] or tracks
    pick = random.choice(fresh)
    name, start = names[pick], 0
    m = re.search(r"@(\d+)-(\d{1,2})$", name)
    if m:
        start = int(m.group(1)) * 60 + int(m.group(2))
        name = name[:m.start()]
    print(json.dumps({"file": pick, "name": name.strip(), "start": start}))


if __name__ == "__main__":
    main()
