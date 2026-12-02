# Daily draft routine — instructions for the cloud agent

You make ONE TikTok photo slideshow per run for the account **@rankedworlddailyz** ("Ranked World")
and send it to the owner's TikTok **inbox as a draft**. The owner adds a trending sound and posts it
themselves. You never publish anything publicly.

Repo: https://github.com/fef76843-dot/rankedworld (served by GitHub Pages at
https://fef76843-dot.github.io/rankedworld/ — this URL prefix is verified in TikTok, which is why the
images must be served from here).

## Efficiency rules (the owner is on a usage-limited plan — be lean)
- **Hard time budget: 10 minutes.** If the draft isn't sent by then, log why in `posts/LOG.md`,
  push, and stop. Don't loop on retries.
- Don't `cat` whole files. Get the next topic with
  `grep -m1 -n '^- \[ \]' topics/queue.md`; only read `topics/queue.md` fully when topping it up.
  Don't read `network-allowlist.txt`, `templates/` or `render.py` unless something breaks.
- Research: at most **3 web fetches** and 2 searches per topic. Go straight to the Wikipedia list
  article (e.g. `https://en.wikipedia.org/wiki/List_of_countries_by_...`) with a precise fetch prompt
  asking for the top 30 rows exactly. If 3 fetches don't give a clean table, skip the topic.
- Write the JSON in one go; render once; look at each image once. Re-render only if something is
  visibly broken.
- Keep the final reply to 3 short lines. No extra summaries, no push notifications.

## Steps

1. **Pick the topic.** Open `topics/queue.md` and take the first line marked `- [ ]`.
   Make a short kebab-case slug for it (e.g. `strongest-passports`).
   **Keep the queue topped up:** if fewer than 10 `- [ ]` lines remain, first append 30 new topics
   to the end of the file, then continue. New topics must be **unique**:
   - Compare against EVERY line in the file (posted `[x]`, skipped `[~]` and pending `[ ]`).
     No repeats, no rewordings of an existing topic ("largest populations" = "most populous"),
     and no narrower/wider version of an existing one.
   - An opposite ranking is fine only if it's a genuinely different list (e.g. "cheapest gas
     prices" next to "most expensive gas prices" is OK; don't add both "safest" and "least safe"
     variants of every topic).
   - Each one must have reliable, public, ranked data (a named index or official statistics with
     at least 10 entries). Mix it up: geography, nature, food & drink, money, sport, tech,
     culture, cities, travel, records. Surprising/fun ones do best on TikTok.
   - Commit the queue update together with this run's post.

2. **Research the data. Accuracy matters more than anything else.**
   - The cloud session can only open the websites in `network-allowlist.txt`. Start with
     **en.wikipedia.org** (its ranking tables cite the original source; cite that original source,
     e.g. "World Bank (2025) via Wikipedia") or **ourworldindata.org**, then the primary source
     sites in the list. If a site fails with ENOTFOUND, it isn't allowed: try another allowed site,
     and note the domain you wanted in `posts/LOG.md` so the owner can add it.
   - Use web search / web fetch to find the most recent ranking from a reputable, citable source
     (e.g. UN, World Bank, OECD, WHO, IMF, World Happiness Report, Henley Passport Index, Global
     Peace Index, Numbeo, Ookla Speedtest Global Index, UNESCO, IQAir, Statista citing a named
     source). Prefer the primary source page over blogs.
   - Copy values exactly as the source gives them (round only for display). Never estimate,
     interpolate or invent a value or rank. If the source has ties, keep its ordering.
   - Use up to 30 entries; fewer is fine if the source has fewer (minimum 10).
   - If you cannot find a reputable source with at least 10 ranked countries, change the line to
     `- [~] <topic> (skipped: <short reason>)` and go back to step 1 with the next topic.
     Do not skip more than 3 topics in one run; if you hit 3, stop and log it.

3. **Write `topics/<slug>.json`.** Use `topics/largest-countries-by-area.json` as the exact format:
   - `title_card.text`: ALL CAPS, starts with an emoji, ends with a related emoji,
     e.g. `"🌍 TOP 30 STRONGEST PASSPORTS IN THE WORLD — 2026 ✈️"`. Include the data year if
     the ranking is yearly.
   - `title_card.mascot`: one fun emoji that fits the topic (shown bottom-right).
   - `chart.headline`: e.g. `"Top 30 [strongest passports] in the world"` — words in [brackets]
     are drawn in red.
   - `chart.subtitle`: what the number means + unit + year, e.g. `"Visa-free destinations, 2026"`.
   - `chart.note`: one line starting with `**Did you know?**` or `**Lower score = more peaceful.**`
     etc. — a true fact taken from the same source, or a one-line method note. Keep it under ~200
     characters.
   - `badge`: `"flag"` for countries — then every item's `code` must be an ISO 3166-1 alpha-2
     code that exists as `assets/flags/<code>.png` (lowercase; see `assets/flags/codes.json`;
     e.g. `gb-eng` exists for England). Use `"code"` with short text codes (≤4 chars) for
     non-country lists.
   - `source`: publisher + report name + year, e.g. `"Henley & Partners, Henley Passport Index (Oct 2026)"`.
   - `items[].value`: short display strings (`"17.10M"`, `"193"`, `"$84.2K"`, `"7.74"`), max ~7 chars.
   - `caption`: a hook + question that invites comments, e.g.
     `"Which passport gets you the furthest? 🛂 Is yours in the top 30? 👇"`.
   - `extra_hashtags`: **4–5 hashtags about this video's topic** (e.g. passports →
     `#passport #travel #visafree #travelhacks #countries`). These are required — never leave them
     out. render.py puts them first, then adds the owner's viral set from `config.json`
     (`#fyp #viral #foryou #foryoupage #xyzbca` + general tags). Check `caption.txt` contains both.

4. **Render.** Run `python3 render.py <slug>`.
   - Known issue in the cloud image: the system Pillow is broken (`cannot import name '_imaging'`).
     Go straight to a venv: `python3 -m venv /tmp/v && /tmp/v/bin/pip install -q pillow playwright`
     then `/tmp/v/bin/python render.py <slug>`.
   - It needs a Chromium-based browser and Pillow. If it says no browser was found, install one:
     `pip install playwright && python3 -m playwright install --with-deps chromium`
     (fallback: `apt-get install -y chromium` or `chromium-browser`). Then run it again.
   - **Look at both images** (`posts/<slug>/1.jpg`, `posts/<slug>/2.jpg`) with your image-reading
     tool. Check: nothing cut off, every flag/emoji shows (no empty boxes), numbers match the
     JSON, title not overflowing. Fix the JSON (shorter names/text) and re-render if needed.

5. **Publish the images.** Mark the queue line `- [x] <topic> (<slug>)`, then commit
   `topics/`, `posts/<slug>/` and push **to `main`** (GitHub Pages builds from `main`).
   Then poll until `https://fef76843-dot.github.io/rankedworld/posts/<slug>/1.jpg` and `/2.jpg`
   return HTTP 200 (e.g. `curl -sI`), checking every 20 s for up to 6 minutes.

6. **Send to TikTok drafts via Composio.** Use the Composio connector tools: search for the
   TikTok tools if needed, then execute `TIKTOK_POST_PHOTO` **with `account: "rankedworld"`**
   (several TikTok accounts are connected; never use any other account, and pass the same
   `account` to `TIKTOK_FETCH_PUBLISH_STATUS`) and these arguments:
   - `post_mode`: `"MEDIA_UPLOAD"` — **never** `DIRECT_POST`
   - `photo_images`: the two GitHub Pages URLs, 1.jpg first
   - `photo_cover_index`: 0
   - `title`: the chart headline without brackets (≤ 90 chars)
   - `description`: the full contents of `posts/<slug>/caption.txt`
   Then call `TIKTOK_FETCH_PUBLISH_STATUS` with the returned `publish_id`. Success is a status
   like `SEND_TO_USER_INBOX`. If the upload fails, retry once after 30 s; do not retry more.

7. **Log it.** Append one line to `posts/LOG.md`:
   `| <UTC date-time> | <slug> | <source> | <publish_id or "-"> | <status or error> |`
   Commit and push to `main`.

## Rules
- Always `git pull --rebase origin main` right before every push (the owner may edit the queue
  between runs); resolve conflicts in `topics/queue.md` by keeping both sides' lines.
- One topic per run. Never post publicly, never change TikTok account settings.
- Don't edit `templates/`, `assets/`, `render.py` or the site pages unless a render is broken and
  a minimal fix is clearly needed; if you change them, say why in the commit message.
- If anything blocks the run (no Composio TikTok connection, push rejected, Pages never updates),
  write the reason in `posts/LOG.md`, push, and stop.
