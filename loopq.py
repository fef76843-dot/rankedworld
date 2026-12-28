#!/usr/bin/env python3
"""
Loopify (@satisfy.loopz) video vault. Every sound becomes 4 videos, rendered on HypnoClip in batches
(no waiting between them): 2x 3,000 Rings (different designs), 1x Elimination (random country names),
1x Thread clash (countries not used last time). Finished renders are compressed into the private repo
loopify-videos under ready/, posted at the regular times, then moved to uploaded/ (never deleted).
State: videos/queue.json (+ readable videos/QUEUE.md) in this repo.

    python3 loopq.py pregen                -> submits renders for the next vault sounds (<= 90 a day,
                                              <= `max_pending` waiting to be harvested)
    python3 loopq.py harvest [minutes]     -> downloads + compresses finished renders into ready/
                                              (default 8 min of work); removes fully harvested sounds
                                              from the sound vault. Prints how many are still pending.
    python3 loopq.py next [--wait S]       -> picks the video to post (template mix:
                                              Rings only since 2026-12-06; no song from the last 6 posts), prints
                                              JSON {file, slug, label, song, title, countries}
    python3 loopq.py done <slug> <publish_id>  -> moves ready/<slug>.mp4 to uploaded/ and marks it UPLOADED

    --pool old  (next and done): the "D" account (@loopifyyz, owner 2026-12-12) gets the RETIRED videos
                (old v1 renders + Elimination/Thread clash), with its own song/template history.
"""
import asyncio
import datetime
import glob
import hashlib
import json
import os
import random
import subprocess
import sys
import time

import hypno
from vault_pick import EXTS, load, save, today, vault

ROOT = os.path.dirname(os.path.abspath(__file__))
QUEUE = os.path.join(ROOT, "videos", "queue.json")
QUEUE_MD = os.path.join(ROOT, "videos", "QUEUE.md")
RINGS = "anneaux3000"
PER_SOUND = [RINGS, RINGS, "elimination", "threadclash"]
LABEL = {RINGS: "Rings", "elimination": "Elimination", "threadclash": "Thread Clash"}
DAILY_CAP, MAX_PENDING = 90, 40
RECENT_SONGS = 6                    # a song is not reused within its last 6 posts (2 days)


def now():
    return datetime.datetime.utcnow().strftime("%Y-%m-%d %H:%M")


def videos_repo():
    for pat in (os.path.join(ROOT, "../loopify-videos"), "/home/*/loopify-videos", "/*/loopify-videos",
                "/*/*/loopify-videos"):
        for c in glob.glob(pat):
            if os.path.isdir(os.path.join(c, ".git")):
                return os.path.abspath(c)
    raise SystemExit("loopify-videos checkout not found")


def qload():
    q = load(QUEUE)
    for k, d in (("videos", []), ("sounds", {}), ("flags_used", [])):
        q.setdefault(k, d)
    if not q.get("drops_v2"):                    # owner 2026-12-05: the old videos go to a separate TikTok;
        for v in q["videos"]:                    # .loopz gets a new vault rendered with hand-set drops
            if v["status"] in ("ready", "rendering"):
                v["status"] = "retired"          # files stay in loopify-videos/ready/ for the other account
        q["sounds_v1"], q["sounds"], q["drops_v2"] = q["sounds"], {}, now()
    if not q.get("rings_only"):                  # owner 2026-12-06: .loopz = Rings only; Elimination, Thread clash
        for v in q["videos"]:                    # and others join the retired pool for the next TikTok account
            if v["status"] == "ready" and v["template"] != RINGS:
                v["status"] = "retired"
        q["rings_only"] = now()
    return q


def qsave(q):
    save(QUEUE, q)
    rows = ["# Loopify video vault", "",
            "RENDERING = on HypnoClip. READY = compressed in loopify-videos/ready, waiting for its slot. "
            "UPLOADED = sent to TikTok, moved to loopify-videos/uploaded (never deleted).", "",
            "| Slug | Video | Sound | Status | Posted (UTC) |", "|---|---|---|---|---|"]
    for v in reversed(q["videos"]):
        kind = LABEL.get(v["template"], v["template"]) + (f" {v['rings']}" if v.get("rings") else "")
        if v.get("countries"):
            kind += " (" + ", ".join(v["countries"][:5]) + ("…" if len(v["countries"]) > 5 else "") + ")"
        rows.append(f"| {v['slug']} | {kind} / {v['theme']} | {v.get('song') or v['sound']} | "
                    f"{v['status'].upper()} | {v.get('posted_at') or ''} |")
    with open(QUEUE_MD, "w", encoding="utf-8") as f:
        f.write("\n".join(rows) + "\n")


def _shazam_cls():
    """Imports shazamio, installing it (and audioop-lts, which pydub needs on Python 3.13+) for THIS
    interpreter if missing."""
    try:
        from shazamio import Shazam
        return Shazam
    except ImportError:
        pkgs = ["shazamio"] + (["audioop-lts"] if sys.version_info >= (3, 13) else [])
        p = subprocess.run([sys.executable, "-m", "pip", "install", "-q", *pkgs],
                           capture_output=True, text=True)
        if p.returncode:
            raise ImportError(f"pip install {' '.join(pkgs)} failed: {(p.stderr or p.stdout).strip()[-150:]}")
        import importlib
        importlib.invalidate_caches()
        from shazamio import Shazam
        return Shazam


def shazam(path):
    try:
        Shazam = _shazam_cls()
        r = asyncio.run(Shazam().recognize(path))
        t = r.get("track") or {}
        if t.get("title"):
            return f"{t['title']} - {t.get('subtitle', '').strip()}".strip(" -"), None
        return None, "no match"
    except Exception as e:                       # report why, so a broken Shazam shows up in the log
        return None, f"{type(e).__name__}: {e}"[:200]


def flags():
    return hypno.call("GET", "/api/catalog")["fight"]["flags"]        # [{key, label, color}]


def ffmpeg():
    try:
        import imageio_ffmpeg
    except ImportError:
        subprocess.run([sys.executable, "-m", "pip", "install", "-q", "imageio-ffmpeg"], check=False)
        import imageio_ffmpeg
    return imageio_ffmpeg.get_ffmpeg_exe()


def compress(src, dst):
    """Same resolution/fps; TikTok re-encodes to about this bitrate anyway, so no visible loss after posting.
    The full video is kept: no fades, no trimming (owner 2026-12-05). Render duration = song length instead."""
    subprocess.run([ffmpeg(), "-y", "-loglevel", "error", "-i", src, "-c:v", "libx264", "-preset", "veryfast",
                    "-crf", "26", "-maxrate", "3M", "-bufsize", "6M", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart", dst], check=True)


DROP_WINDOW = (2.0, 30.0)                    # HypnoClip: the drop must land 2-30 s into the video
DROP_LAND = 28.0                             # late drop: start the song so the drop lands here (owner 2026-12-05)
FLOW_UNDER_S = 35.0                          # songs shorter than this get "once the drop hits, the ball never stops"


def drops():
    """Owner's beat drops from the drop tagger page (loopify-sounds/drops.json): {file: {"drop": s or None}}.
    A sound becomes videos only once it is in here (None = tagged "no drop")."""
    v = vault()
    return load(os.path.join(os.path.dirname(v), "drops.json")) if v else {}


def light_themes(q=None):
    """Light-background themes (owner wants black): never rendered, never posted. List in videos/config.json."""
    return set(load(os.path.join(ROOT, "videos", "config.json")).get("light_themes", []))


def song_len_of(q, v):
    return (q["sounds"].get(v["sound"]) or {}).get("duration")


def video_len(path):
    """Length of a video in seconds (from ffmpeg's header read), or None."""
    p = subprocess.run([ffmpeg(), "-hide_banner", "-i", path], capture_output=True, text=True)
    import re
    m = re.search(r"Duration: (\d+):(\d+):([\d.]+)", p.stderr)
    return int(m[1]) * 3600 + int(m[2]) * 60 + float(m[3]) if m else None


# ---------------------------------------------------------------- pregen
def this_round(q, key):
    """Videos of a song's current round (owner 2026-12-28: old songs are rendered again; see q["again"])."""
    first = (q["sounds"].get(key) or {}).get("round_from", 0)
    return [v for v in q["videos"][first:] if v["sound"] == key]


def unique_files(files):
    """Drop exact copies (same bytes, e.g. "x (1).mp3"); keeps the shortest name."""
    best = {}
    for p in files:
        with open(p, "rb") as f:
            h = hashlib.md5(f.read()).hexdigest()
        if h not in best or len(p) < len(best[h]):
            best[h] = p
    return sorted(best.values())


def cmd_pregen(_):
    q = qload()
    m = hypno.me()
    used = int(((m.get("quota") or {}).get("used")) or 0)
    budget = min(DAILY_CAP - used, MAX_PENDING - sum(v["status"] == "rendering" for v in q["videos"]))
    vdir = vault()
    files = sorted(p for p in glob.glob(os.path.join(vdir, "*")) if p.lower().endswith(EXTS)) if vdir else []
    tags = drops()
    files = unique_files(files)
    again = [p for p in files if os.path.basename(p) in q.get("again", []) and os.path.basename(p) in tags]
    fresh = [p for p in files if os.path.basename(p) not in q["sounds"]]
    waiting = [os.path.basename(p) for p in fresh if os.path.basename(p) not in tags]
    fresh = [p for p in fresh if os.path.basename(p) in tags]    # untagged songs wait for the owner's drop
    random.shuffle(fresh)
    random.shuffle(again)
    fresh += again                               # new songs first, then old songs' next round
    # sounds stored before Shazam worked: look the song up again while the file is still in the vault
    for p in files:
        s = q["sounds"].get(os.path.basename(p))
        if s and not s.get("song") and not s.get("shazam_retried"):
            s["shazam_retried"] = True
            s["song"] = shazam(p)[0]
            for v in q["videos"]:
                if v["sound"] == os.path.basename(p) and s["song"]:
                    v["song"] = s["song"]
    # sounds whose 4 videos were not all accepted last time come first
    todo = []
    for key in q["sounds"]:
        if key in q.get("again", []):            # gets a fresh upload and a whole new round below
            continue
        missing = list(PER_SOUND)
        for v in this_round(q, key):
            if v["template"] in missing:
                missing.remove(v["template"])
        if missing:
            todo.append((key, None, missing))
    todo += [(os.path.basename(p), p, list(PER_SOUND)) for p in fresh]
    light = light_themes(q)                      # black backgrounds only (owner 2026-12-05)
    themes = [t for t in hypno.config()["themes"]["all"] if t not in light]
    fl = flags() if todo else []
    added, notes, stopped = [], [], None
    for key, path, missing in todo:
        if budget < len(missing) or stopped:
            break
        if path:
            try:
                up = hypno.upload(path)
            except SystemExit as e:               # HypnoClip keeps max 20 sounds (each deleted after 24 h)
                stopped = str(e)[:200]
                break
            song, err = shazam(path)
            if err:
                notes.append(f"shazam {os.path.splitext(key)[0]}: {err}")
            q["sounds"][key] = {"upload_id": up["id"], "duration": up["duration"], "song": song,
                                "drop": (tags.get(key) or {}).get("drop"), "round_from": len(q["videos"])}
            if key in q.get("again", []):
                q["again"].remove(key)
        s0 = q["sounds"][key]
        picked = [v["theme"] for v in q["videos"] if v["sound"] == key][-8:]
        for tpl in missing:
            prev = q["videos"][-1]["theme"] if q["videos"] else None
            theme = random.choice([t for t in themes if t != prev and t not in picked])   # 2 rings: 2 designs
            extra, countries, start = {}, None, 0.0
            if tpl == RINGS:
                extra["rings"] = random.choices([3000, 5000, 1000], weights=[70, 10, 20])[0]
                d = s0.get("drop")                  # ball escapes exactly on the owner's beat drop (2026-12-05)
                if d is not None and d >= DROP_WINDOW[0]:     # drop under 2 s: can't be done, render without
                    if d > DROP_WINDOW[1]:                    # too late: skip the song's start instead
                        start = round(d - DROP_LAND, 1)
                    extra["drop_at"] = d                      # song time; it lands (d - start) s into the video
                    n_rings = sum(v["template"] == RINGS for v in this_round(q, key))
                    if (s0.get("duration") or 99) < FLOW_UNDER_S or n_rings % 2 == 0:   # short songs: always;
                        # longer (~1 min) songs: 1 of their 2 Rings videos (50%), so both looks get posted
                        extra["flow_after_drop"] = True
            elif tpl == "elimination":
                countries = [f["label"] for f in random.sample(fl, 12)]
                extra["names"] = ", ".join(countries)
            else:                                                   # threadclash: countries not used lately
                pool = [f for f in fl if f["key"] not in q["flags_used"]]
                if len(pool) < 4:
                    q["flags_used"], pool = [], list(fl)
                balls = random.sample(pool, 4)
                countries = [b["label"] for b in balls]
                extra.update(balls=[{"kind": "flag", "value": b["key"], "label": "", "color": ""} for b in balls],
                             slow_motion="strong", image_rights=False)
            dur = s0["duration"] - start  # MUST = the song length (owner rule), minus any skipped start; no fades
            try:
                s = hypno.submit(tpl, theme, dur, s0["upload_id"], start, extra=extra)
            except SystemExit as e:               # HypnoClip refused (e.g. its queue is full): stop, try next run
                stopped = str(e)[:200]
                break
            if tpl == "threadclash":
                q["flags_used"] += [b["value"] for b in extra["balls"]]
            picked.append(theme)
            slug = f"loop-{datetime.datetime.utcnow():%Y%m%d}-{len(q['videos']) + 1:03d}"
            q["videos"].append({"slug": slug, "render_id": s["render_id"], "sound": key, "song": s0.get("song"),
                                "template": tpl, "rings": extra.get("rings"), "countries": countries,
                                "theme": theme, "duration": s["duration"], "music_start": start, "status": "rendering",
                                "created": now(), "extra": extra})
            added.append(slug)
            budget -= 1
        qsave(q)
    qsave(q)
    print(json.dumps({"submitted": len(added), "hypnoclip_used_today": used + len(added),
                      "stopped_by": stopped, "sounds_left_in_vault": len(fresh), "waiting_for_drop": len(waiting), "notes": notes},
                     ensure_ascii=False))


# ---------------------------------------------------------------- harvest
def harvest_one(q, v, repo, js, wait_s=0):
    """Finished render -> ready/<slug>.mp4. Returns True if harvested."""
    deadline = time.time() + wait_s
    while True:
        st = (js.get(v["render_id"]) or {}).get("status")
        if st in ("done", "error", "failed", "expired") or time.time() >= deadline:
            break
        time.sleep(15)
        js = hypno.jobs()
    if st == "done":
        raw = hypno.download(v["render_id"], v["slug"])
        os.makedirs(os.path.join(repo, "ready"), exist_ok=True)
        v["raw_len"] = video_len(raw)
        compress(raw, os.path.join(repo, "ready", f"{v['slug']}.mp4"))
        os.remove(raw)
        # @satisfy.loopz posts Rings only (owner 2026-12-06); other templates go to the next account's pool
        v["status"] = "ready" if v["template"] == RINGS else "retired"
        return True
    lost = st is None and v["created"] < (datetime.datetime.utcnow() - datetime.timedelta(days=1)).strftime("%Y-%m-%d %H:%M")
    if st in ("error", "failed", "expired") or lost:
        s = q["sounds"].get(v["sound"], {})
        if v.get("retries", 0) < 1 and s.get("upload_id"):
            try:
                v["render_id"] = hypno.submit(v["template"], v["theme"], s["duration"] - v.get("music_start", 0),
                                              s["upload_id"], v.get("music_start", 0),
                                              extra=v.get("extra") or {})["render_id"]
                v["retries"] = v.get("retries", 0) + 1
            except SystemExit as e:               # queue full -> try again next run; sound gone -> give up
                v["last_error"] = str(e)[:160]
                if "upload" in str(e).lower():
                    v["status"] = "failed"
        else:
            v["status"] = "failed"
    return False


def drop_finished_sounds(q):
    removed, vdir = [], vault()
    for key in q["sounds"]:
        vs = [v for v in q["videos"] if v["sound"] == key]
        if vs and all(v["status"] in ("ready", "uploaded", "failed") for v in vs):
            s = q["sounds"][key]
            if s.get("upload_id") and not s.get("hc_deleted"):
                # free its slot on HypnoClip (max 20 stored sounds); HypnoClip also deletes it after 24 h
                try:
                    st, _ = hypno.call("DELETE", f"/api/uploads/{s['upload_id']}", raw=True)
                except Exception as e:
                    st = type(e).__name__
                s["hc_deleted"] = st             # 200/204 = freed; 404/405 = HypnoClip has no delete
            # songs stay in the vault now (owner 2026-12-05: keep them for re-renders)
    return removed


def cmd_harvest(args):
    stop = time.time() + 60 * float(args[0] if args else 8)
    q, repo, done = qload(), videos_repo(), 0
    js = hypno.jobs()
    for v in sorted((v for v in q["videos"] if v["status"] == "rendering"), key=lambda v: v["created"]):
        if time.time() > stop:
            break
        if harvest_one(q, v, repo, js):
            done += 1
            qsave(q)
    removed = drop_finished_sounds(q)
    qsave(q)
    c = {}
    for v in q["videos"]:
        c[v["status"]] = c.get(v["status"], 0) + 1
    finished_waiting = sum(1 for v in q["videos"] if v["status"] == "rendering"
                           and (js.get(v["render_id"]) or {}).get("status") == "done")
    print(json.dumps({"harvested": done, "finished_renders_still_waiting": finished_waiting, "counts": c,
                      "removed_from_sound_vault": len(removed),
                      "hypnoclip_sound_delete": sorted({str(s.get("hc_deleted")) for s in q["sounds"].values()
                                                        if s.get("hc_deleted")})}))


# ---------------------------------------------------------------- next / done
def pool_of(args):
    return "old" if "--pool" in args and args[args.index("--pool") + 1] == "old" else "main"


def in_pool(v, pool):                            # which account a posted video belongs to
    return v.get("pool", "main") == pool


def cmd_next(args):
    wait = int(args[args.index("--wait") + 1]) if "--wait" in args else 0
    pool = pool_of(args)
    q, repo = qload(), videos_repo()
    busy = {v["sound"] for v in q["videos"] if v.get("posted_day") == today() and in_pool(v, pool)}
    if pool == "old":                            # D account: any retired video still in ready/, any template
        ready = [v for v in q["videos"] if v["status"] == "retired" and v["sound"] not in busy
                 and os.path.exists(os.path.join(repo, "ready", f"{v['slug']}.mp4"))]
        wait = 0
    else:
        ready = [v for v in q["videos"] if v["status"] == "ready" and v["sound"] not in busy and v["template"] == RINGS
                 and os.path.exists(os.path.join(repo, "ready", f"{v['slug']}.mp4"))]
    if not ready and wait:                       # empty vault (first run): harvest the oldest render now
        for v in sorted((v for v in q["videos"] if v["status"] == "rendering" and v["sound"] not in busy and v["template"] == RINGS),
                        key=lambda v: v["created"])[:1]:
            if harvest_one(q, v, repo, hypno.jobs(), wait):
                ready = [v]
        qsave(q)
    if not ready:
        print(json.dumps({"file": None, "reason": "nothing ready in the vault (or all sounds posted today)"}))
        return
    # Black backgrounds only (owner 2026-12-05): skip light videos; post one only if nothing else is left.
    light = light_themes()
    ready = [v for v in ready if v["theme"] not in light] or ready
    # Optional minimum length: videos/config.json "min_len" or --min-len (default 0 = any length). Length = the full render (no trimming),
    # Falls back to all ready videos if none is long enough.
    min_len = float(args[args.index("--min-len") + 1]) if "--min-len" in args else float(
        load(os.path.join(ROOT, "videos", "config.json")).get("min_len", 0))
    if min_len:
        def final_len(v):
            s, r = song_len_of(q, v), v.get("raw_len")
            return r or s or 0                     # full video kept, so length = the raw render
        long_ = [v for v in ready if final_len(v) >= min_len]
        ready = long_ or ready
    # No same song twice in a row (owner 2026-12-05): skip songs used in the last RECENT_SONGS posts,
    # then prefer the song posted longest ago (never-posted songs first).
    posted = sorted((p for p in q["videos"] if p["status"] == "uploaded" and p.get("posted_at") and in_pool(p, pool)),
                    key=lambda p: p["posted_at"])
    keys = lambda x: {k.strip().lower() for k in (x.get("song"), x["sound"]) if k}   # same file OR same song name
    last_at = {k: p["posted_at"] for p in posted for k in keys(p)}
    recent = {k for p in posted[-RECENT_SONGS:] for k in keys(p)}
    ready = [v for v in ready if not keys(v) & recent] or ready
    since = lambda v: max((last_at.get(k, "") for k in keys(v)), default="")
    # Template mix follows PER_SOUND (2 Rings : 1 Elimination : 1 Thread clash) over the last 8 posts,
    # so Elimination and Thread clash get their turns instead of Rings every time.
    last8 = [p["template"] for p in posted[-8:]]
    avail = {v["template"] for v in ready}
    tpl = max(avail, key=lambda t: (PER_SOUND.count(t) / len(PER_SOUND) * (len(last8) + 1) - last8.count(t),
                                    t == RINGS))
    v = min((v for v in ready if v["template"] == tpl), key=lambda v: (since(v), v["created"]))
    path = os.path.join(repo, "ready", f"{v['slug']}.mp4")
    song = v.get("song")
    title = None
    if tpl == RINGS:
        title = f"Comment your song requests! | Song name: {song}" if song else "Comment your song requests! 🎵"
    print(json.dumps({"file": path, "slug": v["slug"], "pool": pool, "length_s": round(video_len(path) or 0, 1),
                      "min_len": min_len, "drop_at": (v.get("extra") or {}).get("drop_at"),
                      "template": tpl, "label": LABEL.get(tpl, tpl), "theme": v["theme"], "song": song,
                      "countries": v.get("countries"), "title": title}, ensure_ascii=False))


def cmd_done(args):
    slug, pid = args[0], args[1]
    q, repo = qload(), videos_repo()
    v = next(v for v in q["videos"] if v["slug"] == slug)
    os.makedirs(os.path.join(repo, "uploaded"), exist_ok=True)
    src = os.path.join(repo, "ready", f"{slug}.mp4")
    if os.path.exists(src):
        os.replace(src, os.path.join(repo, "uploaded", f"{slug}.mp4"))
    v.update({"status": "uploaded", "publish_id": pid, "posted_at": now(), "posted_day": today(), "pool": pool_of(args)})
    qsave(q)
    print(json.dumps({"slug": slug, "status": "uploaded"}))


CMDS = {"pregen": cmd_pregen, "harvest": cmd_harvest, "next": cmd_next, "done": cmd_done}

if __name__ == "__main__":
    if len(sys.argv) < 2 or sys.argv[1] not in CMDS:
        sys.exit(__doc__)
    CMDS[sys.argv[1]](sys.argv[2:])
