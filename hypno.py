#!/usr/bin/env python3
"""
HypnoClip helper for the Loopify (@satisfy.loopz) video routine. Standard library only.

    python3 hypno.py me                       -> prints login + quota status (JSON)
    python3 hypno.py login-request <email>    -> asks HypnoClip to email a sign-in link
    python3 hypno.py login-confirm <link>     -> opens that link in this session and checks the login
    python3 hypno.py upload <audio-file>      -> uploads a music track, prints its upload id
    python3 hypno.py render <slug> [--template K] [--theme T] [--duration S]
                            [--music generated|none|<upload-id>] [--music-start S]
        -> starts a render, waits for it, downloads videos/<slug>.mp4 and prints a JSON summary

The login cookie lives in /tmp/hypnoclip-cookies.txt (never commit it). Settings and the
template/theme pools are in videos/config.json.
"""
import http.cookiejar
import json
import os
import random
import re
import sys
import time
import urllib.parse
import urllib.request

BASE = "https://app.hypnoclip.app"
ROOT = os.path.dirname(os.path.abspath(__file__))
JAR_PATH = os.environ.get("HC_COOKIES", "/tmp/hypnoclip-cookies.txt")
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"

jar = http.cookiejar.MozillaCookieJar(JAR_PATH)
if os.path.exists(JAR_PATH):
    jar.load(ignore_discard=True, ignore_expires=True)
opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))


def call(method, path, body=None, headers=None, raw=False):
    url = path if path.startswith("http") else BASE + path
    h = {"User-Agent": UA, "Origin": BASE, "Referer": BASE + "/"}
    data = None
    if body is not None:
        if isinstance(body, (bytes, bytearray)):
            data = bytes(body)
        else:
            data = json.dumps(body).encode()
            h["Content-Type"] = "application/json"
    h.update(headers or {})
    req = urllib.request.Request(url, data=data, method=method, headers=h)
    try:
        with opener.open(req, timeout=120) as r:
            payload = r.read()
            status = r.status
    except urllib.error.HTTPError as e:
        payload, status = e.read(), e.code
    jar.save(ignore_discard=True, ignore_expires=True)
    if raw:
        return status, payload
    try:
        out = json.loads(payload or b"{}")
    except ValueError:
        out = {"_text": payload[:300].decode("utf-8", "replace")}
    if status >= 400:
        raise SystemExit(f"HypnoClip {method} {path} -> {status}: {out.get('error') or out}")
    return out


def me():
    try:
        return call("GET", "/api/me")
    except SystemExit as e:
        return {"user": None, "error": str(e)}


def config():
    with open(os.path.join(ROOT, "videos", "config.json"), encoding="utf-8") as f:
        return json.load(f)


def cmd_me(_):
    m = me()
    print(json.dumps({"logged_in": bool(m.get("user")), "plan": (m.get("user") or {}).get("plan"),
                      "quota": m.get("quota")}, indent=1))


def cmd_login_request(args):
    email = args[0]
    r = call("POST", "/api/auth/request", {"email": email})
    print(json.dumps({"sent": True, "dev_link": bool(r.get("dev_link"))}))


def cmd_login_confirm(args):
    link = args[0].strip()
    u = urllib.parse.urlparse(link.replace("&amp;", "&"))
    host = u.hostname or ""
    q = urllib.parse.parse_qs(u.query)
    if u.scheme != "https" or host not in ("hypnoclip-bd94b.firebaseapp.com", "app.hypnoclip.app", "hypnoclip.app"):
        raise SystemExit(f"Refusing to open a non-HypnoClip link: {host}")
    # HypnoClip emails a Firebase action link whose continueUrl is app.hypnoclip.app/auth/verify?ref=...;
    # its confirm page POSTs {ref, code=oobCode} to /api/auth/verify. Do the same, without a browser.
    cont = urllib.parse.urlparse(q.get("continueUrl", [link])[0])
    if cont.hostname != "app.hypnoclip.app":
        raise SystemExit(f"Unexpected continueUrl host: {cont.hostname}")
    ref = (urllib.parse.parse_qs(cont.query).get("ref") or q.get("ref") or [""])[0]
    code = (q.get("oobCode") or [""])[0]
    if not (ref and code):
        raise SystemExit("Link has no ref/oobCode")
    call("POST", "/api/auth/peek", {"ref": ref, "code": code})
    call("POST", "/api/auth/verify", {"ref": ref, "code": code})
    for _ in range(10):
        if me().get("user"):
            break
        try:
            if call("POST", "/api/auth/pending").get("done"):
                break
        except SystemExit:
            pass
        time.sleep(3)
    m = me()
    if not m.get("user"):
        raise SystemExit("Login link opened but HypnoClip still says logged out")
    print(json.dumps({"logged_in": True, "plan": m["user"].get("plan"), "quota": m.get("quota")}))


def upload(path):
    with open(path, "rb") as f:
        data = f.read()
    if len(data) > 15 * 1024 * 1024:
        raise SystemExit("Track is over HypnoClip's 15 MB limit")
    up = call("POST", "/api/uploads", data, {"X-Filename": urllib.parse.quote(os.path.basename(path)),
                                             "Content-Type": "application/octet-stream"})
    return {"id": up.get("id"), "name": up.get("name"), "duration": up.get("duration")}


def cmd_upload(args):
    print(json.dumps(upload(args[0])))


def opt(args, name, default=None):
    if name in args:
        i = args.index(name)
        return args[i + 1]
    return default


def submit(template=None, theme=None, duration=None, music="generated", music_start=0, rings=None, extra=None):
    """Starts one render on HypnoClip and returns at once: {render_id, template, theme, duration, plan}."""
    cfg = config()
    m = me()
    if not m.get("user"):
        raise SystemExit("NOT_LOGGED_IN")
    plan = m["user"].get("plan", "free")
    template = template or random.choice(cfg["templates"]["free" if plan == "free" else "all"])
    theme = theme or random.choice(cfg["themes"]["free" if plan == "free" else "all"])
    max_d = cfg["duration"].get(plan, cfg["duration"]["free"])
    duration = min(max_d, max(5, round(float(duration or max_d))))   # = song length, nearest whole second
    body = dict(cfg["defaults"])
    body.update({"template": template, "theme": theme, "duration": duration, "variants": 1})
    body.update(extra or {})
    if rings:
        body["rings"] = int(rings)
    if music in ("generated", "none"):
        body.update({"music": music, "music_upload": ""})
    else:                                             # an upload id from `hypno.py upload`
        body.update({"music": "upload", "music_upload": music, "music_start": float(music_start or 0),
                     "rights": True})                 # the owner confirmed they may use the vault tracks
    if plan != "free":
        body["watermark"] = False
    r = call("POST", "/api/renders", body)
    rid = (r.get("ids") or [None])[0]
    if not rid:
        raise SystemExit(f"No render id returned: {r}")
    return {"render_id": rid, "template": template, "theme": theme, "duration": duration, "plan": plan}


def jobs():
    """{render_id: job} for everything HypnoClip still keeps (Studio keeps videos 7 days)."""
    return {j.get("id"): j for j in call("GET", "/api/renders").get("renders", [])}


def download(rid, slug, wait_s=0):
    """Waits up to wait_s for render rid, then saves videos/<slug>.mp4. Returns the path."""
    deadline = time.time() + wait_s
    while True:
        job = jobs().get(rid)
        if (job and job.get("status") in ("done", "error", "failed", "expired")) or time.time() >= deadline:
            break
        time.sleep(15)
    if not job or job.get("status") != "done":
        raise SystemExit(f"Render {rid} not ready: {(job or {}).get('status')}")
    os.makedirs(os.path.join(ROOT, "videos"), exist_ok=True)
    out = os.path.join(ROOT, "videos", f"{slug}.mp4")
    status, data = call("GET", job["video"], raw=True)
    if status != 200 or len(data) < 50_000:
        raise SystemExit(f"Download failed: HTTP {status}, {len(data)} bytes")
    with open(out, "wb") as f:
        f.write(data)
    return out


def cmd_render(args):
    slug = args[0]
    s = submit(opt(args, "--template"), opt(args, "--theme"), opt(args, "--duration"),
               opt(args, "--music", "generated"), opt(args, "--music-start", 0), opt(args, "--rings"))
    out = download(s["render_id"], slug, int(config().get("render_timeout_s", 900)))
    print(json.dumps(dict(s, file=os.path.relpath(out, ROOT), bytes=os.path.getsize(out))))


CMDS = {"me": cmd_me, "login-request": cmd_login_request, "login-confirm": cmd_login_confirm,
        "upload": cmd_upload, "render": cmd_render}

if __name__ == "__main__":
    if len(sys.argv) < 2 or sys.argv[1] not in CMDS:
        sys.exit(__doc__)
    CMDS[sys.argv[1]](sys.argv[2:])
