"""Dzxly AI - Profile Card renderer (Vercel Python function, satu file).
GET /api/card?nama=Dzxly&lvl=12&xp=7000&rank=3&total=40&cmds=210&pp=<url foto, opsional>
Mengembalikan JPEG 1024x512 yang disesuaikan dengan stats pengguna.
"""
import io, math, os, sys, urllib.request
from functools import lru_cache
from http.server import BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageFilter, ImageChops

S = 2
W, H = 1024 * S, 512 * S
PURPLE = (139, 92, 246); CYAN = (56, 189, 248); PINK = (236, 72, 153); GOLD = (255, 200, 70)
TIERS = [(50, "MITOS"), (30, "LEGENDA"), (20, "ELITE"), (10, "VETERAN"), (5, "PETUALANG"), (1, "PEMULA")]


def font(bold, size):
    f = ImageFont.load_default(size=int(size * S))
    f.bold = bool(bold)
    return f


_orig_text = ImageDraw.ImageDraw.text


def _text(self, xy, text, fill=None, font=None, *a, **k):
    if font is not None and getattr(font, "bold", False) and "stroke_width" not in k:
        k["stroke_width"] = max(1, int(font.size * 0.03))
        k["stroke_fill"] = fill
    return _orig_text(self, xy, text, fill, font, *a, **k)


ImageDraw.ImageDraw.text = _text


def grad(w, h, a, b, diag=True):
    gy, gx = np.mgrid[0:h, 0:w].astype(np.float32)
    t = ((gy / h) * 0.3 + (gx / w) * 0.7) if diag else gx / w
    t = t[..., None]
    arr = np.array(a, np.float32) * (1 - t) + np.array(b, np.float32) * t
    return Image.fromarray(arr.astype(np.uint8)).convert("RGBA")


@lru_cache(maxsize=1)
def _bg_bytes():
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    c0 = np.array([14, 11, 38]); c1 = np.array([22, 16, 60])
    t = (xx / W * 0.5 + yy / H * 0.5)[..., None]
    base = c0 * (1 - t) + c1 * t

    def glow(cx, cy, r, col, k):
        d = np.sqrt((xx - cx * S) ** 2 + (yy - cy * S) ** 2) / (r * S)
        return (np.clip(1 - d, 0, 1) ** 2 * k)[..., None] * np.array(col, np.float32)
    base += glow(120, 60, 520, (110, 70, 230), 0.85)
    base += glow(960, 500, 520, (20, 150, 200), 0.8)
    base += glow(520, 260, 380, (60, 40, 140), 0.25)
    img = Image.fromarray(np.clip(base, 0, 255).astype(np.uint8)).convert("RGBA")
    dots = Image.new("RGBA", (W, H), (0, 0, 0, 0)); dd = ImageDraw.Draw(dots)
    for x in range(0, W, 26 * S):
        for y in range(0, H, 26 * S):
            dd.ellipse((x - 1.2 * S, y - 1.2 * S, x + 1.2 * S, y + 1.2 * S), fill=(255, 255, 255, 22))
    img = Image.alpha_composite(img, dots)
    m = 40 * S
    box = (m, m, W - m, H - m)
    sh = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(sh).rounded_rectangle((box[0], box[1] + 14 * S, box[2], box[3] + 14 * S), 44 * S, fill=(0, 0, 0, 150))
    img = Image.alpha_composite(img, sh.filter(ImageFilter.GaussianBlur(26 * S)))
    gl = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(gl).rounded_rectangle(box, 44 * S, fill=(255, 255, 255, 16))
    img = Image.alpha_composite(img, gl)
    bm = Image.new("L", (W, H), 0)
    ImageDraw.Draw(bm).rounded_rectangle(box, 44 * S, outline=255, width=3 * S)
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0)); layer.paste(grad(W, H, PURPLE, CYAN), (0, 0), bm)
    img = Image.alpha_composite(img, layer)
    buf = io.BytesIO(); img.save(buf, "PNG")
    return buf.getvalue()


def clean(text, limit=22):
    out = "".join(c for c in str(text) if ord(c) < 0x250 or 0x370 <= ord(c) <= 0x4FF)
    out = " ".join(out.split())
    return (out[:limit - 2] + "..") if len(out) > limit else (out or "Pengguna")


def fetch_avatar(url):
    try:
        p = urlparse(url)
        host = (p.hostname or "").lower()
        if p.scheme not in ("http", "https") or not host.endswith((".whatsapp.net", ".whatsapp.com", ".fbcdn.net")):
            return None
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=4) as r:
            data = r.read(3_000_000)
        return Image.open(io.BytesIO(data)).convert("RGB")
    except Exception:
        return None


def paste_masked(base, src, mask):
    layer = Image.new("RGBA", base.size, (0, 0, 0, 0)); layer.paste(src, (0, 0), mask)
    return Image.alpha_composite(base, layer)


def render(nama, lvl, xp, rank, total, cmds, pp=None):
    img = Image.open(io.BytesIO(_bg_bytes())).convert("RGBA")

    def ov(fn):
        nonlocal img
        L = Image.new("RGBA", (W, H), (0, 0, 0, 0)); fn(ImageDraw.Draw(L)); img = Image.alpha_composite(img, L)

    lvl = max(1, min(50, lvl)); xp = max(0, xp)
    gelar = next(n for lim, n in TIERS if lvl >= lim)
    if lvl >= 50:
        pct, nxt = 1.0, xp
    else:
        lo = 50 * lvl * (lvl - 1); hi = 50 * lvl * (lvl + 1)
        pct, nxt = max(0.0, min(1.0, (xp - lo) / (hi - lo))), hi
    m = 40 * S

    # ---- avatar ----
    cx, cy, r = 250 * S, 262 * S, 128 * S
    gl = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(gl).ellipse((cx - r - 8 * S, cy - r - 8 * S, cx + r + 8 * S, cy + r + 8 * S), fill=(120, 90, 255, 150))
    img = Image.alpha_composite(img, gl.filter(ImageFilter.GaussianBlur(26 * S)))
    gm = Image.new("L", (W, H), 0); gd = ImageDraw.Draw(gm)
    gd.ellipse((cx - r, cy - r, cx + r, cy + r), fill=255); gd.ellipse((cx - r + 9 * S, cy - r + 9 * S, cx + r - 9 * S, cy + r - 9 * S), fill=0)
    img = paste_masked(img, grad(W, H, PINK, CYAN), gm)
    ri = r - 18 * S
    ov(lambda D: D.ellipse((cx - ri, cy - ri, cx + ri, cy + ri), fill=(18, 14, 48, 255)))
    dm = Image.new("L", (W, H), 0); ImageDraw.Draw(dm).ellipse((cx - ri, cy - ri, cx + ri, cy + ri), fill=255)
    av = fetch_avatar(pp) if pp else None
    if av:
        side = 2 * ri
        sq = min(av.size); l = (av.width - sq) // 2; t = (av.height - sq) // 2
        av = av.crop((l, t, l + sq, t + sq)).resize((side, side), Image.LANCZOS).convert("RGBA")
        full = Image.new("RGBA", (W, H), (0, 0, 0, 0)); full.paste(av, (cx - ri, cy - ri))
        full.putalpha(ImageChops.multiply(full.getchannel("A"), dm))
        img = Image.alpha_composite(img, full)
    else:
        ini = clean(nama, 3)[:1].upper()
        f = font(True, 120)
        lay = Image.new("L", (W, H), 0); ld = ImageDraw.Draw(lay)
        bb = ld.textbbox((0, 0), ini, font=f)
        ld.text((cx - (bb[2] + bb[0]) / 2, cy - (bb[3] + bb[1]) / 2), ini, font=f, fill=255)
        img = paste_masked(img, grad(W, H, (170, 140, 255), (90, 210, 250)), lay)
    d = ImageDraw.Draw(img)
    for i in range(60):
        a = math.radians(i * 6 - 90); r1 = r + 16 * S; r2 = r + (26 if i % 5 == 0 else 21) * S
        d.line((cx + r1 * math.cos(a), cy + r1 * math.sin(a), cx + r2 * math.cos(a), cy + r2 * math.sin(a)),
               fill=(255, 255, 255, 170) if i % 5 == 0 else (255, 255, 255, 70), width=int(2 * S))

    # ---- level badge (hex + angka level) ----
    bx, by, br = cx + r * 0.78, cy + r * 0.78, 46 * S
    hexp = lambda rad: [(bx + rad * math.cos(math.radians(60 * i - 90)), by + rad * math.sin(math.radians(60 * i - 90))) for i in range(6)]
    hg = Image.new("RGBA", (W, H), (0, 0, 0, 0)); ImageDraw.Draw(hg).polygon(hexp(br), fill=(255, 200, 70, 200))
    img = Image.alpha_composite(img, hg.filter(ImageFilter.GaussianBlur(14 * S)))
    hm = Image.new("L", (W, H), 0); ImageDraw.Draw(hm).polygon(hexp(br), fill=255)
    img = paste_masked(img, grad(W, H, (255, 226, 120), (255, 150, 40)), hm)
    d = ImageDraw.Draw(img)
    d.polygon(hexp(br - 7 * S), fill=(30, 20, 60, 255))
    lf = font(True, 34 if lvl < 100 else 28)
    bb = d.textbbox((0, 0), str(lvl), font=lf)
    d.text((bx - (bb[2] + bb[0]) / 2, by - (bb[3] + bb[1]) / 2 + 2 * S), str(lvl), font=lf, fill=(255, 214, 90, 255))

    # ---- right side ----
    tx = 430 * S; bx1 = W - m - 60 * S
    d.text((tx, 92 * S), "P R O F I L E   C A R D   ·   D Z X L Y   A I", font=font(False, 13), fill=(165, 160, 225, 255))
    # name (shrink to fit)
    name = clean(nama, 20); size = 58
    while size > 30 and ImageDraw.Draw(img).textlength(name, font=font(True, size)) > (bx1 - tx - 90 * S):
        size -= 2
    nf = font(True, size)
    g = Image.new("RGBA", (W, H), (0, 0, 0, 0)); ImageDraw.Draw(g).text((tx, 118 * S), name, font=nf, fill=(120, 140, 255, 170))
    img = Image.alpha_composite(img, g.filter(ImageFilter.GaussianBlur(14 * S)))
    d = ImageDraw.Draw(img); d.text((tx, 118 * S), name, font=nf, fill=(255, 255, 255, 255))
    # gelar pill
    pf = font(True, 14); pw = d.textlength(gelar, font=pf) + 36 * S
    px0, py0 = tx, 196 * S
    pm = Image.new("L", (W, H), 0); ImageDraw.Draw(pm).rounded_rectangle((px0, py0, px0 + pw, py0 + 30 * S), 15 * S, outline=255, width=2 * S)
    ov(lambda D: D.rounded_rectangle((px0, py0, px0 + pw, py0 + 30 * S), 15 * S, fill=(255, 255, 255, 18)))
    img = paste_masked(img, grad(W, H, PURPLE, CYAN, diag=False), pm)
    d = ImageDraw.Draw(img); d.text((px0 + 18 * S, py0 + 6 * S), gelar, font=pf, fill=(235, 232, 255, 255))
    # XP bar
    by0, bh = 262 * S, 22 * S
    d.text((tx, by0 - 26 * S), "LEVEL PROGRESS", font=font(True, 12), fill=(170, 165, 230, 255))
    right = "MAX LEVEL" if lvl >= 50 else f"{xp:,} / {nxt:,} XP".replace(",", ".")
    d.text((bx1 - d.textlength(right, font=font(False, 12)), by0 - 26 * S), right, font=font(False, 12), fill=(170, 165, 230, 255))
    ov(lambda D: D.rounded_rectangle((tx, by0, bx1, by0 + bh), bh // 2, fill=(255, 255, 255, 30), outline=(255, 255, 255, 50), width=S))
    fill_to = tx + max(bh, int((bx1 - tx) * pct))
    fg = Image.new("RGBA", (W, H), (0, 0, 0, 0)); ImageDraw.Draw(fg).rounded_rectangle((tx, by0, fill_to, by0 + bh), bh // 2, fill=(90, 150, 255, 200))
    img = Image.alpha_composite(img, fg.filter(ImageFilter.GaussianBlur(10 * S)))
    fm = Image.new("L", (W, H), 0); ImageDraw.Draw(fm).rounded_rectangle((tx, by0, fill_to, by0 + bh), bh // 2, fill=255)
    img = paste_masked(img, grad(W, H, PURPLE, CYAN, diag=False), fm)
    d = ImageDraw.Draw(img)
    d.ellipse((fill_to - 9 * S, by0 + bh // 2 - 9 * S, fill_to + 9 * S, by0 + bh // 2 + 9 * S), fill=(255, 255, 255, 255))
    for i in range(1, 10):
        x = tx + (bx1 - tx) * i / 10
        if x < fill_to - 12 * S or x > fill_to + 12 * S:
            d.line((x, by0 + 4 * S, x, by0 + bh - 4 * S), fill=(10, 8, 30, 120), width=int(2 * S))
    # chips
    cw = (bx1 - tx - 2 * 18 * S) // 3; chh, cy0 = 88 * S, 318 * S
    rk = f"#{rank}"; vals = [(str(lvl), "LEVEL", GOLD, f"{gelar.title()}"),
                             (f"{xp:,}".replace(",", "."), "TOTAL XP", CYAN, "Terus kumpulkan"),
                             (rk, "PERINGKAT", PINK, f"dari {total} pengguna")]
    for i, (v, lab, acc, sub) in enumerate(vals):
        x0 = tx + i * (cw + 18 * S)
        ov(lambda D, x0=x0: D.rounded_rectangle((x0, cy0, x0 + cw, cy0 + chh), 20 * S, fill=(255, 255, 255, 18), outline=(255, 255, 255, 55), width=S))
        d = ImageDraw.Draw(img)
        d.rounded_rectangle((x0 + 16 * S, cy0 + 16 * S, x0 + 22 * S, cy0 + chh - 16 * S), 3 * S, fill=acc + (255,))
        d.text((x0 + 36 * S, cy0 + 12 * S), lab, font=font(True, 11), fill=(165, 160, 225, 255))
        vs = 30
        while vs > 16 and d.textlength(v, font=font(True, vs)) > cw - 50 * S:
            vs -= 2
        d.text((x0 + 36 * S, cy0 + 28 * S), v, font=font(True, vs), fill=(255, 255, 255, 255))
        d.text((x0 + 36 * S, cy0 + 66 * S), sub[:22], font=font(False, 11), fill=(150, 146, 205, 255))
    d = ImageDraw.Draw(img)
    d.text((tx, H - m - 62 * S), f"{cmds} perintah dipakai  ·  ketik .profil kapan saja", font=font(False, 14), fill=(150, 146, 205, 255))
    for (px, py, sx, sy) in ((m + 20 * S, m + 20 * S, 1, 1), (W - m - 20 * S, m + 20 * S, -1, 1), (m + 20 * S, H - m - 20 * S, 1, -1), (W - m - 20 * S, H - m - 20 * S, -1, -1)):
        d.line((px, py, px + sx * 26 * S, py), fill=(170, 150, 255, 170), width=int(2 * S))
        d.line((px, py, px, py + sy * 26 * S), fill=(170, 150, 255, 170), width=int(2 * S))
    out = img.convert("RGB").resize((1024, 512), Image.LANCZOS)
    buf = io.BytesIO(); out.save(buf, "JPEG", quality=88, optimize=True)
    return buf.getvalue()


def _int(q, k, default=0):
    try:
        return int(float(q.get(k, [default])[0]))
    except Exception:
        return default


class handler(BaseHTTPRequestHandler):
    def do_GET(self):
        q = parse_qs(urlparse(self.path).query)
        try:
            body = render(q.get("nama", ["Pengguna"])[0], _int(q, "lvl", 1), _int(q, "xp"), _int(q, "rank", 1),
                          _int(q, "total", 1), _int(q, "cmds"), q.get("pp", [None])[0])
            self.send_response(200); self.send_header("Content-Type", "image/jpeg")
            self.send_header("Cache-Control", "public, max-age=60")
        except Exception as e:
            body = f"error: {e}".encode(); self.send_response(500); self.send_header("Content-Type", "text/plain")
        self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)
