"""Mở link video TikTok: khớp /video/{id} trực tiếp, hoặc mở link RÚT GỌN vt.tiktok.com theo redirect.
Cache ra file .vt_cache.json (cạnh module) để bước pull + latest_post_date DÙNG CHUNG trong cùng 1 job CI
→ mỗi short link chỉ gọi mạng 1 lần. Chỉ cần link — không cần shop đồng bộ.
"""
from __future__ import annotations
import json, os, re
import requests

VID_RE = re.compile(r"/video/(\d{15,25})")
SHORT_RE = re.compile(r"https?://vt\.tiktok\.com/[A-Za-z0-9._/-]+")
UA = "Mozilla/5.0 (iPhone; CPU iPhone OS 16_0 like Mac OS X)"
_CACHE = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".vt_cache.json")
try:
    _c = json.load(open(_CACHE, encoding="utf-8"))
except Exception:
    _c = {}
_n = 0
stat = {"short_ok": 0, "short_fail": 0}


def _flush():
    try:
        json.dump(_c, open(_CACHE, "w", encoding="utf-8"))
    except Exception:
        pass


flush = _flush


def _open_short(url):          # theo redirect → url đích có /video/{id} (hoặc dựng lại từ body)
    try:
        r = requests.get(url, allow_redirects=True, timeout=15, headers={"User-Agent": UA})
        if VID_RE.search(r.url):
            return r.url
        m = VID_RE.search(r.text[:8000])
        return f"https://www.tiktok.com/video/{m.group(1)}" if m else None
    except Exception:
        return None


def resolve_url(link):         # 1 link → url đầy đủ có /video/{id} | None
    if not link:
        return None
    if VID_RE.search(link):
        return link
    m = SHORT_RE.search(link)
    if not m:
        return None
    key = m.group(0).rstrip("/")
    if key in _c:
        return _c[key]
    global _n
    res = _open_short(key)
    _c[key] = res
    stat["short_ok" if res else "short_fail"] += 1
    _n += 1
    if _n % 10 == 0:
        _flush()
    return res


def resolve_vids(text):        # 1 đoạn (nhiều link) → list video_id, gồm cả link rút gọn
    ids = VID_RE.findall(text or "")
    for sl in SHORT_RE.findall(text or ""):
        full = resolve_url(sl)
        if full:
            mm = VID_RE.search(full)
            if mm:
                ids.append(mm.group(1))
    return ids
