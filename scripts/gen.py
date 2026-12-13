"""Build the 'Titoot's Lair' profile README: assets/*.svg, assets/header.png and README.md.

Inputs: data/profile.json (text, links, CTF results), src/ (banner, avatar, pixel font),
the blog's RSS feed + post pages (write-up cards), and the GitHub GraphQL API
(repos tagged with the showcase topic, stars, contributions). Needs GITHUB_TOKEN.
Run from the repo root:  python scripts/gen.py
"""
import base64, html, io, json, math, os, pathlib, re, urllib.parse, urllib.request
from email.utils import parsedate_to_datetime
from PIL import Image, ImageDraw, ImageFont
from fontTools.ttLib import TTFont
from fontTools import subset

ROOT = pathlib.Path(__file__).resolve().parent.parent
SRC, ASSETS = ROOT / "src", ROOT / "assets"
CFG = json.loads((ROOT / "data/profile.json").read_text(encoding="utf-8"))
RAW = f"https://raw.githubusercontent.com/{CFG['login']}/{CFG['login']}/main/assets/"
UA = {"User-Agent": "profile-readme-generator"}
E = html.escape

# ---------------------------------------------------------------- network
def get(url, data=None, headers=None):
    req = urllib.request.Request(url, data=data, headers={**UA, **(headers or {})})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read()

def graphql(query):
    token = os.environ["GITHUB_TOKEN"]
    out = json.loads(get("https://api.github.com/graphql", json.dumps({"query": query}).encode(),
                         {"Authorization": f"bearer {token}", "Content-Type": "application/json"}))
    if "errors" in out:
        raise RuntimeError(out["errors"])
    return out["data"]

# ---------------------------------------------------------------- colours (blog hue 320)
def oklch(L, C, h):
    hr = math.radians(h); A, B = C * math.cos(hr), C * math.sin(hr)
    l_ = L + 0.3963377774 * A + 0.2158037573 * B
    m_ = L - 0.1055613458 * A - 0.0638541728 * B
    s_ = L - 0.0894841775 * A - 1.2914855480 * B
    l, m, s = l_ ** 3, m_ ** 3, s_ ** 3
    rgb = (4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s,
           -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s,
           -0.0041960863 * l - 0.7034186147 * m + 1.7076147010 * s)
    f = lambda x: round(255 * (12.92 * x if (x := max(0, min(1, x))) <= 0.0031308 else 1.055 * x ** (1 / 2.4) - 0.055))
    return "#%02x%02x%02x" % tuple(f(c) for c in rgb)

HUE = 320
T = {
    "dark": dict(page="#0d1117", card=oklch(.23, .015, HUE), pri=oklch(.75, .14, HUE),
                 chip=oklch(.33, .035, HUE), chiptx=oklch(.80, .1, HUE), tx="#ecebf0",
                 meta="#a7a1ad", line="#ffffff1f", gold="#e3b341", ok="#56d364", wip="#e3b341"),
    "light": dict(page="#ffffff", card=oklch(.975, .01, HUE), pri=oklch(.66, .15, HUE),
                  chip=oklch(.94, .03, HUE), chiptx=oklch(.50, .13, HUE), tx=oklch(.25, .02, HUE),
                  meta="#6b6470", line="#0000001a", gold="#b08300", ok="#1a7f37", wip="#9a6700"),
}
SANS = "-apple-system,'Segoe UI','Noto Sans',Helvetica,Arial,sans-serif"

# ---------------------------------------------------------------- pixel font (Pixelify Sans, OFL)
PX_TTF = SRC / "PixelifySans-Regular.ttf"
_pf = TTFont(PX_TTF); _cmap = _pf.getBestCmap(); _hmtx = _pf["hmtx"]; _upm = _pf["head"].unitsPerEm

def pw(s, size):
    """Advance width of s in Pixelify at size px (missing glyphs ~0.6em)."""
    return sum(_hmtx[_cmap[ord(c)]][0] if ord(c) in _cmap else _upm * .6 for c in s) * size / _upm

def sw(s, size, bold=False):
    """Rough width of s in the system sans."""
    return len(s) * size * (.56 if bold else .52)

def px_face(text):
    f = TTFont(PX_TTF)
    opts = subset.Options(); opts.flavor = "woff2"
    s = subset.Subsetter(opts); s.populate(text="".join(sorted(set(text))) + " "); s.subset(f)
    b = io.BytesIO(); f.save(b)
    return ("@font-face{font-family:'Px';src:url(data:font/woff2;base64,%s) format('woff2')}"
            % base64.b64encode(b.getvalue()).decode())

# ---------------------------------------------------------------- svg helpers
def cover(im, w, h):
    im = im.convert("RGB")
    r = max(w / im.width, h / im.height)
    im = im.resize((math.ceil(im.width * r), math.ceil(im.height * r)), Image.Resampling.LANCZOS)
    l, t = (im.width - w) // 2, (im.height - h) // 3
    return im.crop((l, t, l + w, t + h))

def data_uri(im, q=84):
    b = io.BytesIO(); im.save(b, "JPEG", quality=q)
    return "data:image/jpeg;base64," + base64.b64encode(b.getvalue()).decode()

def wrap(text, maxw, size, bold=False, lines=3):
    out, cur = [], ""
    for word in text.split():
        nxt = (cur + " " + word).strip()
        if sw(nxt, size, bold) <= maxw:
            cur = nxt
        else:
            out.append(cur); cur = word
    out.append(cur)
    if len(out) > lines:
        out = out[:lines]; out[-1] = out[-1].rstrip(".,") + "…"
    return out

def svg(w, h, body, css, label, px_text=""):
    face = px_face(px_text) if px_text else ""
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}" '
            f'role="img" aria-label="{E(label)}"><title>{E(label)}</title>'
            f"<style>{face}.px{{font-family:'Px',{SANS}}}.sans{{font-family:{SANS}}}{css}"
            "@media (prefers-reduced-motion:reduce){*{animation:none!important}}</style>"
            + body + "</svg>")

def chip(x, y, text, t, px=True, size=13, fill=None, color=None):
    w = (pw(text, size) if px else sw(text, size)) + 18
    return (f'<rect x="{x}" y="{y}" width="{w:.1f}" height="{size + 11}" rx="{(size + 11) / 2}" fill="{fill or t["chip"]}"/>'
            f'<text x="{x + 9}" y="{y + size + 4.5}" class="{"px" if px else "sans"}" font-size="{size}" '
            f'fill="{color or t["chiptx"]}">{E(text)}</text>'), w

def write(name, theme, content):
    (ASSETS / f"{name}-{theme}.svg").write_text(content, encoding="utf-8", newline="\n")

# ---------------------------------------------------------------- 1. banner header
TAGLINES = CFG["taglines"]
GIF = SRC / "banner.gif"
GIF_URI = "data:image/gif;base64," + base64.b64encode(GIF.read_bytes()).decode()
TITLE_SH = [(8, "#00000055"), (7, "#3d2415"), (6, "#4a2e1a"), (5, "#5a3520"), (4, "#6b4226"),
            (3, "#6b4226"), (2, "#6b4226"), (1, "#6b4226")]
SUB_SH = [(4, "#00000055"), (3, "#4a2e1a"), (2, "#5a3520"), (1, "#6b4226")]

def shadow_text(x, y, text, size, layers, anchor="start"):
    o = [f'<text x="{x + d}" y="{y + d}" class="px" font-size="{size}" fill="{c}" text-anchor="{anchor}">{E(text)}</text>'
         for d, c in layers]
    o.append(f'<text x="{x}" y="{y}" class="px" font-size="{size}" fill="#fff" text-anchor="{anchor}">{E(text)}</text>')
    return "".join(o)

def typewriter(cx, y, size):
    """SMIL typewriter over TAGLINES. The un-animated frame shows the first tagline in full."""
    type_s, del_s, pause, gap = .05, .03, 2.2, .35
    sched, t = [], 0.0
    for i, s in enumerate(TAGLINES):
        n = len(s)
        if i == 0:  # starts typed, gets deleted, and is typed again at the very end of the loop
            sched.append([i, None, 0.0, pause, pause + n * del_s]); t = pause + n * del_s + gap
        else:
            ts = t; te = ts + n * type_s; pe = te + pause; de = pe + n * del_s
            sched.append([i, ts, te, pe, de]); t = de + gap
    sched[0][1] = t; total = t + len(TAGLINES[0]) * type_s
    body, defs = [], []
    for i, ts, te, pe, de in sched:
        s = TAGLINES[i]; n = len(s); x0 = cx - pw(s, size) / 2
        widths = [pw(s[:k], size) for k in range(n + 1)]
        typing = [(ts + (k - 1) * type_s, widths[k] + 6) for k in range(1, n + 1)]
        deleting = [(pe + k * del_s, widths[n - k] + (6 if k < n else 0)) for k in range(1, n + 1)]
        ev = [(0, widths[n] + 6)] + deleting + typing if i == 0 else [(0, 0)] + typing + deleting
        kt = ";".join(f"{a / total:.5f}" for a, _ in ev); vals = ";".join(f"{b:.1f}" for _, b in ev)
        curx = ";".join(f"{x0 + b - 3 if b else x0:.1f}" for _, b in ev)
        on = [(0, 1), (de, 0), (ts, 1)] if i == 0 else [(0, 0), (ts, 1), (de, 0)]
        okt = ";".join(f"{a / total:.5f}" for a, _ in on); ov = ";".join(str(b) for _, b in on)
        anim = f'dur="{total:.2f}s" repeatCount="indefinite" calcMode="discrete"'
        defs.append(f'<clipPath id="tw{i}"><rect x="{x0 - 2:.1f}" y="{y - size * 1.1:.1f}" '
                    f'width="{widths[n] + 6 if i == 0 else 0:.1f}" height="{size * 1.7:.1f}">'
                    f'<animate attributeName="width" {anim} keyTimes="{kt}" values="{vals}"/></rect></clipPath>')
        body.append(f'<g clip-path="url(#tw{i})">{shadow_text(round(x0, 1), y, s, size, SUB_SH)}</g>'
                    f'<rect class="blink" x="{x0 + widths[n] + 3 if i == 0 else x0:.1f}" y="{y - size * .8:.1f}" '
                    f'width="{size * .45:.1f}" height="{size * .95:.1f}" fill="#fff" opacity="{1 if i == 0 else 0}">'
                    f'<animate attributeName="x" {anim} keyTimes="{kt}" values="{curx}"/>'
                    f'<animate attributeName="opacity" {anim} keyTimes="{okt}" values="{ov}"/></rect>')
    return "".join(defs), "".join(body)

def waves(W, H, color):
    o, css = [], []
    for n, (amp, period, base, op, dur) in enumerate([(7, W / 2, H - 26, .35, 9), (6, W / 3, H - 20, .6, 13), (5, W / 2, H - 13, 1, 7)]):
        pts = [f"{x},{base + amp * math.sin(2 * math.pi * x / period + n):.1f}" for x in range(0, 2 * W + 1, 6)]
        o.append(f'<path class="wv{n}" d="M0,{H} L{" L".join(pts)} L{2 * W},{H} Z" fill="{color}" opacity="{op}"/>')
        css.append(f"@keyframes wv{n}{{to{{transform:translateX(-{W}px)}}}}.wv{n}{{animation:wv{n} {dur}s linear infinite}}")
    return "".join(o), "".join(css)

def header_geom(layout):
    W, H = (846, 330) if layout == "wide" else (420, 300)
    tsize = 64 if layout == "wide" else 40
    ssize = 22 if layout == "wide" else min(15, 380 / max(pw(s, 1) for s in TAGLINES))
    rsize = 15 if layout == "wide" else 12
    ty = H * .40; sy = ty + tsize * .85; ry = sy + ssize + 22
    return W, H, tsize, ssize, rsize, ty, sy, ry

def header(theme, layout):
    t = T[theme]; role = CFG["role"]
    W, H, tsize, ssize, rsize, ty, sy, ry = header_geom(layout)
    tdefs, tbody = typewriter(W / 2, sy, ssize)
    wv, wcss = waves(W, H, t["page"])
    rw = pw(role, rsize) + 28
    body = (f'<defs><clipPath id="r"><rect width="{W}" height="{H}" rx="14"/></clipPath>'
            f'<linearGradient id="g" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#000" stop-opacity=".15"/>'
            f'<stop offset=".55" stop-color="#000" stop-opacity=".35"/><stop offset="1" stop-color="{oklch(.16, .014, HUE)}" stop-opacity=".75"/></linearGradient>'
            f'{tdefs}</defs><g clip-path="url(#r)">'
            f'<image href="{GIF_URI}" width="{W}" height="{H}" preserveAspectRatio="xMidYMid slice"/>'
            f'<rect width="{W}" height="{H}" fill="url(#g)"/>'
            + shadow_text(W / 2, ty, CFG["title"], tsize, TITLE_SH if layout == "wide" else TITLE_SH[3:], anchor="middle")
            + tbody
            + f'<rect x="{(W - rw) / 2:.1f}" y="{ry:.1f}" width="{rw:.1f}" height="{rsize + 14}" rx="{(rsize + 14) / 2}" fill="{t["pri"]}" opacity=".92"/>'
            f'<text x="{W / 2}" y="{ry + rsize + 5:.1f}" class="px" font-size="{rsize}" fill="#fff" text-anchor="middle">{E(role)}</text>'
            + wv + "</g>")
    css = wcss + ".blink{animation:bl 1s steps(1,end) infinite}@keyframes bl{50%{fill-opacity:0}}"
    label = f"{CFG['title']}. Security researcher and cybersecurity engineer. " + " ".join(TAGLINES)
    write(f"header-{layout}", theme, svg(W, H, body, css, label, CFG["title"] + "".join(TAGLINES) + role))

def header_png():
    """Still PNG of the wide header (first tagline, no waves) for clients that skip the SVG."""
    S = 2; W, H, tsize, ssize, rsize, ty, sy, ry = (v * S for v in header_geom("wide"))
    W, H = int(W), int(H)
    g = Image.open(GIF); g.seek(0)
    img = cover(g, W, H).convert("RGBA")
    grad = Image.new("RGBA", (W, H)); gd = ImageDraw.Draw(grad)
    end = tuple(int(oklch(.16, .014, HUE)[i:i + 2], 16) for i in (1, 3, 5))
    for y in range(H):
        p = y / H
        a = .15 + (.35 - .15) * p / .55 if p < .55 else .35 + (.75 - .35) * (p - .55) / .45
        c = (0, 0, 0) if p < .55 else tuple(round(e * (p - .55) / .45) for e in end)
        gd.line([(0, y), (W, y)], fill=c + (round(a * 255),))
    img = Image.alpha_composite(img, grad)
    layer = Image.new("RGBA", (W, H)); d = ImageDraw.Draw(layer)
    ft, fs, fr = (ImageFont.truetype(str(PX_TTF), round(v)) for v in (tsize, ssize, rsize))
    for dd, c in TITLE_SH:
        d.text((W / 2 + dd * S, ty + dd * S), CFG["title"], font=ft, fill=c, anchor="ms")
    d.text((W / 2, ty), CFG["title"], font=ft, fill="#ffffff", anchor="ms")
    for dd, c in SUB_SH:
        d.text((W / 2 + dd * S, sy + dd * S), TAGLINES[0], font=fs, fill=c, anchor="ms")
    d.text((W / 2, sy), TAGLINES[0], font=fs, fill="#ffffff", anchor="ms")
    rw = pw(CFG["role"], rsize / S) * S + 28 * S
    d.rounded_rectangle([(W - rw) / 2, ry, (W + rw) / 2, ry + rsize + 14 * S], radius=(rsize + 14 * S) / 2,
                        fill=T["dark"]["pri"] + "eb")
    d.text((W / 2, ry + rsize + 5 * S), CFG["role"], font=fr, fill="#ffffff", anchor="ms")
    img = Image.alpha_composite(img, layer)
    mask = Image.new("L", (W, H)); ImageDraw.Draw(mask).rounded_rectangle([0, 0, W - 1, H - 1], radius=14 * S, fill=255)
    img.putalpha(mask)
    img.quantize(256, method=Image.Quantize.FASTOCTREE, dither=Image.Dither.FLOYDSTEINBERG).save(ASSETS / "header.png", optimize=True)

# ---------------------------------------------------------------- 2. link buttons
def slug(s):
    return re.sub(r"[^a-z0-9]", "", s.lower())

def button(theme, text, primary):
    t = T[theme]; size = 15; w = pw(text, size) + 34; h = 34
    fill, col = (t["pri"], "#fff") if primary else (t["chip"], t["chiptx"])
    body = (f'<rect x="1" y="1" width="{w:.1f}" height="{h}" rx="{h / 2}" fill="{fill}"/>'
            f'<text x="{w / 2 + 1:.1f}" y="{h / 2 + 6:.1f}" class="px" font-size="{size}" fill="{col}" text-anchor="middle">{E(text)}</text>')
    write("btn-" + slug(text), theme, svg(math.ceil(w + 2), h + 2, body, "", text, text))

# ---------------------------------------------------------------- 3. player card
def bar(x, y, w, label, frac, note, color, t):
    segs = 12; sw_ = (w - (segs - 1) * 3) / segs; filled = round(frac * segs)
    o = [f'<text x="{x}" y="{y + 13}" class="px" font-size="15" fill="{t["tx"]}">{E(label)}</text>']
    for k in range(segs):
        o.append(f'<rect x="{x + 34 + k * (sw_ + 3):.1f}" y="{y + 1}" width="{sw_:.1f}" height="14" rx="2" '
                 f'fill="{color if k < filled else t["chip"]}"/>')
    o.append(f'<text x="{x + 34 + w + 10:.1f}" y="{y + 13}" class="px" font-size="13" fill="{t["meta"]}">{E(note)}</text>')
    return "".join(o)

def player(theme, layout, stats):
    t = T[theme]; pc = CFG["player"]; ctfs = CFG["ctfs"]
    best = min(ctfs, key=lambda c: (c["rank"], -c["year"]))
    chips = [f"★ {stats['stars']} stars", f"{stats['contrib']} contributions / yr", f"{len(ctfs)} CTFs ranked",
             f"best: #{best['rank']} {best['event'].split()[0]} {str(best['year'])[2:]}"]
    wide = layout == "wide"
    W, H, av, ax = (846, 236, 188, 24) if wide else (420, 372, 120, 20)
    cx = ax + av + (30 if wide else 20)
    avatar = data_uri(cover(Image.open(SRC / "avatar.jpg"), av * 2, av * 2))
    o = [f'<rect x=".5" y=".5" width="{W - 1}" height="{H - 1}" rx="14" fill="{t["card"]}" stroke="{t["line"]}"/>',
         f'<clipPath id="av"><rect x="{ax}" y="24" width="{av}" height="{av}" rx="14"/></clipPath>',
         f'<image href="{avatar}" x="{ax}" y="24" width="{av}" height="{av}" clip-path="url(#av)"/>',
         f'<rect x="{ax}" y="24" width="{av}" height="{av}" rx="14" fill="none" stroke="{t["pri"]}" stroke-width="3"/>']
    c, w = chip(cx, 26, "PLAYER 1", t, size=12, fill=t["pri"], color="#fff"); o.append(c)
    if wide:
        o.append(f'<text x="{cx + w + 10}" y="38" class="px" font-size="12" fill="{t["meta"]}">{E(pc["status"])}</text>')
    o.append(f'<text x="{cx}" y="{82 if wide else 80}" class="px" font-size="{38 if wide else 32}" fill="{t["tx"]}">{E(CFG["login"])}</text>')
    roles = [r.strip() for r in CFG["role"].split("·")]
    cls_lines = ["class: " + " / ".join(roles)] if wide else roles
    for k, s in enumerate(cls_lines):
        o.append(f'<text x="{cx}" y="{(108 if wide else 104) + k * 18}" class="sans" font-size="14.5" fill="{t["meta"]}">{E(s)}</text>')
    if wide:
        o.append(f'<text x="{cx}" y="130" class="sans" font-size="14.5" fill="{t["meta"]}">main: {E(pc["focus"])}</text>')
    x0 = cx if wide else ax; x, y = x0, (146 if wide else 168)
    for s in chips:
        c, w = chip(x, y, s, t, size=13)
        if x + w > W - 20:
            x, y = x0, y + 32
            c, w = chip(x, y, s, t, size=13)
        o.append(c); x += w + 8
    by = y + 44
    for k, b in enumerate(pc["bars"]):
        o.append(bar(x0, by + 24 * k, 220 if wide else 190, b["label"], b["fill"], b["note"], b.get("color", t["pri"]), t))
    if not wide:
        o.append(f'<text x="{ax}" y="{by + 70}" class="sans" font-size="13.5" fill="{t["meta"]}">{E(pc["focus"])}</text>')
        o.append(f'<text x="{ax}" y="{H - 18}" class="px" font-size="12" fill="{t["meta"]}">{E(pc["status"])}</text>')
    label = (f"Player card: {CFG['login']}, {' and '.join(roles)}. {stats['stars']} stars, "
             f"{stats['contrib']} contributions this year, {len(ctfs)} ranked CTFs, best #{best['rank']} at {best['event']} {best['year']}.")
    px_txt = "PLAYER 1" + pc["status"] + CFG["login"] + "".join(b["label"] + b["note"] for b in pc["bars"]) + "".join(chips)
    write(f"player-{layout}", theme, svg(W, H, "".join(o), "", label, px_txt))

# ---------------------------------------------------------------- 4. cards (write-ups, projects)
CW, IMG_H = 400, 176
STATUS = {"shipped": "ok", "in progress": "wip"}

def placeholder_cover(text, t, w, h, sub=""):
    """Pink pixel-grid cover for items with no image."""
    o = [f'<rect width="{w}" height="{h}" fill="{t["chip"]}"/>']
    for gx in range(0, w, 16):
        for gy in range(0, h, 16):
            if (gx * 7 + gy * 13) % 5 == 0:
                o.append(f'<rect x="{gx + 2}" y="{gy + 2}" width="12" height="12" fill="{t["pri"]}" opacity=".18"/>')
    size = min(40, (w - 40) / max(pw(text, 1), 1))
    cy = h / 2 + size * .35 - (9 if sub else 0)
    o.append(f'<text x="{w / 2}" y="{cy:.1f}" class="px" font-size="{size:.1f}" fill="{t["chiptx"]}" text-anchor="middle">{E(text)}</text>')
    if sub:
        o.append(f'<text x="{w / 2}" y="{cy + 26:.1f}" class="px" font-size="14" fill="{t["tx"]}" opacity=".7" text-anchor="middle">{E(sub)}</text>')
    return "".join(o)

def card_frame(t, H, cover_svg, tag=None, tagfill=None, img_h=IMG_H):
    o = [f'<rect x=".5" y=".5" width="{CW - 1}" height="{H - 1}" rx="14" fill="{t["card"]}" stroke="{t["line"]}"/>',
         f'<clipPath id="c"><path d="M14,0 H{CW - 14} A14,14 0 0 1 {CW},14 V{img_h} H0 V14 A14,14 0 0 1 14,0 Z"/></clipPath>',
         f'<g clip-path="url(#c)">{cover_svg}</g>']
    if tag:
        c, _ = chip(12, 12, tag, t, size=12, fill=tagfill or t["pri"], color="#fff"); o.append(c)
    return o

def card_svg(W, H, parts, label, px_text):
    # 6px transparent margin so neighbouring cards get a gap on GitHub
    return svg(W + 12, H + 12, '<g transform="translate(6,6)">' + "".join(parts) + "</g>", "", label, px_text)

def post_card(theme, p, idx):
    t = T[theme]; H = 300
    cover_svg = (f'<image href="{p["cover"]}" width="{CW}" height="{IMG_H}" preserveAspectRatio="xMidYMid slice"/>'
                 if p["cover"] else placeholder_cover(p["short"], t, CW, IMG_H))
    o = card_frame(t, H, cover_svg, "latest" if idx == 0 else None)
    lines = wrap(p["title"], CW - 52, 17, bold=True, lines=2)
    o.append(f'<rect x="20" y="{IMG_H + 20}" width="4" height="{len(lines) * 22 - 4}" rx="2" fill="{t["pri"]}"/>')
    for k, s in enumerate(lines):
        o.append(f'<text x="34" y="{IMG_H + 35 + k * 22}" class="sans" font-size="17" font-weight="700" fill="{t["tx"]}">{E(s)}</text>')
    meta = f'{p["date"]}  ·  {p["mins"]} min read'
    o.append(f'<text x="20" y="{H - 22}" class="px" font-size="13" fill="{t["meta"]}">{E(meta)}</text>')
    o.append(f'<text x="{CW - 20}" y="{H - 22}" class="px" font-size="14" fill="{t["pri"]}" text-anchor="end">read →</text>')
    write(f"post-{idx}", theme, card_svg(CW, H, o, f'Write-up: {p["title"]} ({p["date"]})',
                                         "latest" + meta + "read →" + p["short"]))

def project_card(theme, p, idx):
    t = T[theme]; H = 254; IH = 140
    o = card_frame(t, H, placeholder_cover(p["name"], t, CW, IH, p["kind"]), p["status"], t[STATUS[p["status"]]], IH)
    if p["stars"]:
        s = f'★ {p["stars"]}'; w = pw(s, 13) + 18
        c, _ = chip(CW - 12 - w, 12, s, t, size=13, fill="#000000aa", color="#fff"); o.append(c)
    for k, s in enumerate(wrap(p["description"], CW - 40, 13.5, lines=3)):
        o.append(f'<text x="20" y="{IH + 28 + k * 18}" class="sans" font-size="13.5" fill="{t["meta"]}">{E(s)}</text>')
    x = 20
    for s in p["tech"][:4]:
        c, w = chip(x, H - 36, s, t, size=12); o.append(c); x += w + 6
    write(f"proj-{idx}", theme, card_svg(CW, H, o, f'Project: {p["name"]}. {p["description"]}',
                                         p["name"] + p["kind"] + p["status"] + "".join(p["tech"]) + "★ 0123456789"))

# ---------------------------------------------------------------- 5. CTF log
def ctf_log(theme, layout):
    t = T[theme]; ctfs = CFG["ctfs"]
    cols = 2 if layout == "wide" else 1
    W = 846 if layout == "wide" else 420
    colw = (W - 20 * (cols + 1)) / cols; rh = 56
    rows = math.ceil(len(ctfs) / cols); H = 20 + rows * (rh + 10) + 10
    o = []
    for k, c in enumerate(ctfs):
        col, r = (k // rows, k % rows)  # column-major: newest read down the left column
        x = 20 + col * (colw + 20); y = 20 + r * (rh + 10)
        rank = c["rank"]; hot = rank == 1
        o.append(f'<rect x="{x}" y="{y}" width="{colw:.1f}" height="{rh}" rx="12" fill="{t["card"]}" '
                 f'stroke="{t["gold"] if hot else t["line"]}" stroke-width="{2 if hot else 1}"/>')
        bf = t["gold"] if hot else (t["pri"] if rank <= 6 else t["chip"])
        bc = "#fff" if rank <= 6 else t["chiptx"]
        o.append(f'<rect x="{x + 10}" y="{y + 10}" width="52" height="{rh - 20}" rx="8" fill="{bf}"/>'
                 f'<text x="{x + 36}" y="{y + rh / 2 + 7}" class="px" font-size="20" fill="{bc}" text-anchor="middle">#{rank}</text>')
        o.append(f'<text x="{x + 76}" y="{y + 25}" class="px" font-size="17" fill="{t["tx"]}">{E(c["event"])} {c["year"]}</text>'
                 f'<text x="{x + 76}" y="{y + 44}" class="sans" font-size="13" fill="{t["meta"]}">rev category · as {E(c["team"])}</text>')
        if hot:
            o.append(f'<text x="{x + colw - 14:.1f}" y="{y + 25}" class="px" font-size="13" fill="{t["gold"]}" text-anchor="end">champion</text>')
    label = "CTF log, reverse engineering category: " + "; ".join(
        f"#{c['rank']} {c['event']} {c['year']} as {c['team']}" for c in ctfs)
    write(f"ctf-{layout}", theme, svg(W, H, "".join(o), "", label,
                                      "".join(c["event"] for c in ctfs) + "#0123456789 champion"))

# ---------------------------------------------------------------- 6. section titles
HEADINGS = [("posts", "Latest from the Lair", "fresh write-ups from titoot.dev"),
            ("projects", "Things I've built", "tools I ship and keep breaking"),
            ("ctf", "CTF log", "reverse engineering category, newest first")]

def heading(theme, name, text, sub):
    t = T[theme]; size = 26
    w = math.ceil(max(pw(text, size), pw(sub, 13)) + 34) + 4
    body = (f'<rect x="0" y="9" width="8" height="8" fill="{t["pri"]}"/><rect x="8" y="17" width="8" height="8" fill="{t["pri"]}" opacity=".55"/>'
            f'<text x="26" y="28" class="px" font-size="{size}" fill="{t["tx"]}">{E(text)}</text>'
            f'<text x="26" y="50" class="px" font-size="13" fill="{t["meta"]}">{E(sub)}</text>')
    write(f"h-{name}", theme, svg(w, 58, body, "", text, text + sub))

# ---------------------------------------------------------------- data
def load_posts():
    rss = get(CFG["rss"]).decode("utf-8")
    posts = []
    for item in re.findall(r"<item>(.*?)</item>", rss, re.S)[:CFG["posts"]]:
        tag = lambda k: html.unescape(re.search(rf"<{k}>(.*?)</{k}>", item, re.S).group(1)).strip()
        title, url = tag("title"), tag("link")
        body = re.sub(r"<[^>]+>", " ", tag("content:encoded"))
        page = get(url).decode("utf-8")
        # the post's cover is the object-cover <img> whose alt is the post title (others are the avatar etc.)
        src = next((m.group(1) for m in re.finditer(r'<img src="([^"]+)" alt="([^"]*)"[^>]*class="w-full h-full object-cover"', page)
                    if html.unescape(m.group(2)) == title), None)
        cov = data_uri(cover(Image.open(io.BytesIO(get(urllib.parse.urljoin(url, src)))), CW * 2, IMG_H * 2)) if src else None
        short = title.split("|")[-1].strip() if "|" in title else " ".join(title.split()[:2])
        posts.append(dict(title=title, url=url, cover=cov, short=short,
                          date=parsedate_to_datetime(tag("pubDate")).strftime("%Y-%m-%d"),
                          mins=max(1, round(len(re.findall(r"\w+", body)) / 200))))
    return posts

def load_github():
    q = """query { user(login: "%s") {
      contributionsCollection { contributionCalendar { totalContributions } }
      repositories(ownerAffiliations: OWNER, privacy: PUBLIC, first: 100, orderBy: {field: STARGAZERS, direction: DESC}) {
        nodes { name description url isFork stargazerCount
                repositoryTopics(first: 20) { nodes { topic { name } } }
                languages(first: 3, orderBy: {field: SIZE, direction: DESC}) { nodes { name } } } } } }""" % CFG["login"]
    u = graphql(q)["user"]
    repos = u["repositories"]["nodes"]
    pc = CFG["projects"]
    topics = lambda r: {n["topic"]["name"] for n in r["repositoryTopics"]["nodes"]}
    picked = [r for r in repos if pc["topic"] in topics(r)]
    if not picked:  # nothing tagged yet: fall back to the repos named in overrides, in that order
        by_name = {r["name"]: r for r in repos}
        picked = [by_name[n] for n in pc["overrides"] if n in by_name]
    projects = []
    for r in picked[:pc["max"]]:
        ov = pc["overrides"].get(r["name"], {})
        projects.append(dict(
            name=r["name"], url=r["url"], stars=r["stargazerCount"],
            status="in progress" if pc["wip_topic"] in topics(r) else "shipped",
            kind=ov.get("kind", ""), description=ov.get("description", r["description"] or ""),
            tech=ov.get("tech", [n["name"] for n in r["languages"]["nodes"]])))
    stats = dict(contrib=u["contributionsCollection"]["contributionCalendar"]["totalContributions"],
                 stars=sum(r["stargazerCount"] for r in repos if not r["isFork"]))
    return projects, stats

# ---------------------------------------------------------------- README
def pic(name, alt, width=None):
    w = f' width="{width}"' if width else ""
    return (f'<picture><source media="(prefers-color-scheme: dark)" srcset="{RAW}{name}-dark.svg">'
            f'<img src="{RAW}{name}-light.svg" alt="{E(alt)}"{w}></picture>')

def pic_responsive(name, alt, fallback=None):
    return (f'<picture><source media="(prefers-color-scheme: dark) and (max-width: 600px)" srcset="{RAW}{name}-phone-dark.svg">'
            f'<source media="(max-width: 600px)" srcset="{RAW}{name}-phone-light.svg">'
            f'<source media="(prefers-color-scheme: dark)" srcset="{RAW}{name}-wide-dark.svg">'
            + (f'<source media="(prefers-color-scheme: light)" srcset="{RAW}{name}-wide-light.svg">'
               f'<img src="{RAW}{fallback}" alt="{E(alt)}" width="846"></picture>' if fallback else
               f'<img src="{RAW}{name}-wide-light.svg" alt="{E(alt)}"></picture>'))

def readme(posts, projects):
    site = CFG["site"]
    btns = " ".join(f'<a href="{l["url"]}">{pic("btn-" + slug(l["text"]), l["text"])}</a>' for l in CFG["links"])
    post_cards = "\n".join(f'<a href="{p["url"]}">{pic(f"post-{i}", p["title"], 412)}</a>' for i, p in enumerate(posts))
    proj_cards = "\n".join(f'<a href="{p["url"]}">{pic(f"proj-{i}", p["name"], 412)}</a>' for i, p in enumerate(projects))
    title = E(CFG["title"])
    return f"""<!-- Generated by scripts/gen.py from data/profile.json. Edit those, not this file. -->
<div align="center">

<a href="{site}">{pic_responsive("header", f"{title}: security researcher and cybersecurity engineer", "header.png")}</a>

{btns}

</div>

{pic_responsive("player", "Player card: security researcher and cybersecurity engineer")}

{pic("h-posts", "Latest from the Lair")}

<p align="center">
{post_cards}
</p>

{pic("h-projects", "Things I've built")}

<p align="center">
{proj_cards}
</p>

{pic("h-ctf", "CTF log")}

{pic_responsive("ctf", "CTF log")}

<p align="center"><sub>meow · more on <a href="{site}">titoot.dev</a></sub></p>
"""

def main():
    ASSETS.mkdir(exist_ok=True)
    posts = load_posts()
    projects, stats = load_github()
    for old in list(ASSETS.glob("post-*.svg")) + list(ASSETS.glob("proj-*.svg")):
        old.unlink()  # card counts can shrink
    for th in T:
        for lay in ("wide", "phone"):
            header(th, lay); player(th, lay, stats); ctf_log(th, lay)
        for l in CFG["links"]:
            button(th, l["text"], l.get("primary", False))
        for i, p in enumerate(posts):
            post_card(th, p, i)
        for i, p in enumerate(projects):
            project_card(th, p, i)
        for name, text, sub in HEADINGS:
            heading(th, name, text, sub)
    header_png()
    (ROOT / "README.md").write_text(readme(posts, projects), encoding="utf-8", newline="\n")
    print(f"{len(posts)} posts, {len(projects)} projects, {stats}")

if __name__ == "__main__":
    main()
