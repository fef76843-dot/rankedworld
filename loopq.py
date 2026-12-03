#!/usr/bin/env python3
"""
Ready-video queue for Loopify (@satisfy.loopz). Videos are pre-rendered on HypnoClip (which keeps them
7 days on Studio) and wait there until posted. State: videos/queue.json, readable copy: videos/QUEUE.md.

    python3 loopq.py refresh             -> update render statuses; deletes a sound from the vault once all
                                            of its videos are ready (commit the loopify-sounds checkout after)
    python3 loopq.py pregen [target]     -> keeps `target` (default config buffer) videos ready/rendering:
                                            takes the next vault sound, renders its remaining uses at once
                                            (3 per sound: 2x Rings + 1x Elimination or Color Race)
    python3 loopq.py next rings|race [--wait S]
                                         -> picks a ready video (sound not posted today), downloads
                                            videos/<slug>.mp4, prints JSON incl. caption title
    python3 loopq.py done <slug> <publish_id>   -> marks it UPLOADED (kept in the list, never deleted)
"""
import asyncio
import datetime
import glob
import json
import os
import random
import re
import sys

import hypno
from vault_pick import EXTS, MAX_USES, USED, load, save, today, vault

ROOT = os.path.dirname(os.path.abspath(__file__))
QUEUE = os.path.join(ROOT, "videos", "queue.json")
QUEUE_MD = os.path.join(ROOT, "videos", "QUEUE.md")
RINGS, RACES = "anneaux3000", ("elimination", "course")
LABEL = {"anneaux3000": "3,000 Rings", "elimination": "Elimination", "course": "Color Race"}


def now():
    return datetime.datetime.utcnow().strftime("%Y-%m-%d %H:%M")


def qload():
    q = load(QUEUE)
    q.setdefault("videos", [])
    q.setdefault("sounds", {})
    return q


def qsave(q):
    save(QUEUE, q)
    rows = ["# Loopify video queue", "", "READY = rendered on HypnoClip, waiting to be posted. "
            "UPLOADED = sent to TikTok (kept here, never deleted).", "",
            "| Slug | Video | Sound | Status | Posted (UTC) |", "|---|---|---|---|---|"]
    for v in reversed(q["videos"]):
        kind = LABEL.get(v["template"], v["template"]) + (f" ({v['rings']})" if v.get("rings") else "")
        rows.append(f"| {v['slug']} | {kind} / {v['theme']} | {v.get('song') or v['sound']} | "
                    f"{v['status'].upper()} | {v.get('posted_at') or ''} |")
    with open(QUEUE_MD, "w", encoding="utf-8") as f:
        f.write("\n".join(rows) + "\n")


def shazam(path):
    try:
        from shazamio import Shazam
        r = asyncio.run(Shazam().recognize(path))
        t = r.get("track") or {}
        if t.get("title"):
            return f"{t['title']} - {t.get('subtitle', '').strip()}".strip(" -"), None
        return None, "no match"
    except Exception as e:                       # report why, so a broken Shazam shows up in the log
        return None, f"{type(e).__name__}: {e}"[:120]


def posted_today(q):
    return {v["sound"] for v in q["videos"] if v.get("posted_day") == today()}


def cmd_refresh(_):
    q = qload()
    js = hypno.jobs()
    for v in q["videos"]:
        if v["status"] not in ("rendering", "ready"):
            continue
        st = (js.get(v["render_id"]) or {}).get("status")
        if v["status"] == "ready":
            if st in (None, "expired"):
                v["status"] = "expired"
        elif st == "done":
            v["status"] = "ready"
        elif st in ("error", "failed", "expired") or (st is None and v.get("retries", 0) < 1):
            s = q["sounds"].get(v["sound"], {})
            if v.get("retries", 0) < 1 and s.get("upload_id"):
                v["render_id"] = hypno.submit(v["template"], v["theme"], s["duration"], s["upload_id"],
                                              0, v.get("rings"))["render_id"]
                v["retries"] = v.get("retries", 0) + 1
            else:
                v["status"] = "failed"
    removed = []
    vdir = vault()
    for key, s in q["sounds"].items():
        vs = [v for v in q["videos"] if v["sound"] == key]
        if vs and all(v["status"] in ("ready", "uploaded") for v in vs) and vdir:
            p = os.path.join(vdir, key)
            if os.path.exists(p):
                os.remove(p)                     # all its videos exist now: the sound leaves the vault
                removed.append(key)
            s["status"] = "rendered"
    qsave(q)
    c = {}
    for v in q["videos"]:
        c[v["status"]] = c.get(v["status"], 0) + 1
    print(json.dumps({"counts": c, "removed_from_vault": removed}, ensure_ascii=False))


def cmd_pregen(args):
    q = qload()
    target = int(args[0]) if args else int(hypno.config().get("buffer", 9))
    have = sum(v["status"] in ("ready", "rendering") for v in q["videos"])
    legacy = load(USED)
    vdir = vault()
    files = sorted(p for p in glob.glob(os.path.join(vdir, "*")) if p.lower().endswith(EXTS)) if vdir else []
    fresh = [p for p in files if os.path.basename(p) not in q["sounds"]]
    random.shuffle(fresh)
    themes = hypno.config()["themes"]["all"]
    added, notes = [], []
    while have < target and fresh:
        path = fresh.pop()
        key = os.path.basename(path)
        left = MAX_USES - len(legacy.get(key, []))
        if left <= 0:
            continue
        up = hypno.upload(path)
        song, err = shazam(path)
        if err:
            notes.append(f"shazam {key}: {err}")
        q["sounds"][key] = {"upload_id": up["id"], "duration": up["duration"], "song": song, "status": "rendering"}
        for tpl in [RINGS, RINGS, "race"][-left:]:
            if tpl == "race":
                tpl = RACES[sum(v["template"] in RACES for v in q["videos"]) % 2]   # alternate per video
            rings = (5000 if random.random() < 0.25 else 3000) if tpl == RINGS else None
            prev = q["videos"][-1]["theme"] if q["videos"] else None
            theme = random.choice([t for t in themes if t != prev])
            s = hypno.submit(tpl, theme, up["duration"], up["id"], 0, rings)
            slug = f"loop-{datetime.datetime.utcnow():%Y%m%d}-{len(q['videos']) + 1:03d}"
            q["videos"].append({"slug": slug, "render_id": s["render_id"], "sound": key, "song": song,
                                "template": tpl, "rings": rings, "theme": theme, "duration": s["duration"],
                                "status": "rendering", "created": now()})
            added.append(slug)
            have += 1
        qsave(q)
    print(json.dumps({"submitted": added, "ready_or_rendering": have,
                      "sounds_left_in_vault": len(fresh), "notes": notes}, ensure_ascii=False))


def cmd_next(args):
    kind = args[0]
    wait = int(args[args.index("--wait") + 1]) if "--wait" in args else 0
    q = qload()
    busy = posted_today(q)
    race_today = RACES[datetime.date.today().timetuple().tm_yday % 2]     # elimination on even days

    def rank(v):
        want = (v["template"] == RINGS) if kind == "rings" else (v["template"] in RACES)
        return (not want, kind == "race" and v["template"] != race_today, v["status"] != "ready", v["created"])

    cands = sorted((v for v in q["videos"] if v["status"] in ("ready", "rendering") and v["sound"] not in busy),
                   key=rank)
    if not cands:
        print(json.dumps({"file": None, "reason": "no ready video (vault empty or all sounds used today)"}))
        return
    v = cands[0]
    path = hypno.download(v["render_id"], v["slug"], wait if v["status"] == "rendering" else 0)
    v["status"] = "ready"
    qsave(q)
    song = v.get("song")
    title = None
    if v["template"] == RINGS:
        title = f"Comment your song requests! | Song name: {song}" if song else "Comment your song requests! 🎵"
    print(json.dumps({"file": os.path.relpath(path, ROOT), "slug": v["slug"], "template": v["template"],
                      "label": LABEL[v["template"]], "theme": v["theme"], "song": song,
                      "title": title}, ensure_ascii=False))


def cmd_done(args):
    slug, pid = args[0], args[1]
    q = qload()
    v = next(v for v in q["videos"] if v["slug"] == slug)
    v.update({"status": "uploaded", "publish_id": pid, "posted_at": now(), "posted_day": today()})
    qsave(q)
    print(json.dumps({"slug": slug, "status": "uploaded"}))


CMDS = {"refresh": cmd_refresh, "pregen": cmd_pregen, "next": cmd_next, "done": cmd_done}

if __name__ == "__main__":
    if len(sys.argv) < 2 or sys.argv[1] not in CMDS:
        sys.exit(__doc__)
    CMDS[sys.argv[1]](sys.argv[2:])
