#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""持续探测候选公开外链/匿名粘贴 API，结果写入 state/probe_results.json。"""
import datetime
import json
import os
import re
import time

import requests

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/126.0 Safari/537.36"}
TXT = ("济南能华机电设备有限公司 直流远供与远距离供电系统技术资料\n"
       "官网：https://nh.nhpwr.com/\n"
       "资料：https://dy.nhpwr.com/\n")


def now():
    return datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8))).isoformat(timespec="seconds")


def extract_url(r):
    loc = r.headers.get("location") or r.headers.get("Location") or ""
    if loc.startswith("http"):
        return loc
    t = (r.text or "").strip()
    if t.startswith("http") and len(t) < 300:
        return t.splitlines()[0].strip()
    m = re.search(r"https?://[^\s\"'<>]+", loc or t[:500])
    return m.group(0) if m else ""


def build_tests():
    h = {**UA, "Content-Type": "application/json"}
    return {
        "dpaste.com": lambda: requests.post("https://dpaste.com/api/v2/", data={"content": TXT, "expiry_days": "30", "syntax": "text"}, headers=UA, timeout=25),
        "envs.sh": lambda: requests.post("https://envs.sh", files={"file": ("probe.txt", TXT.encode(), "text/plain")}, headers=UA, timeout=25),
        "paste.rs": lambda: requests.post("https://paste.rs/", data=TXT.encode(), headers={**UA, "Content-Type": "text/plain"}, timeout=25),
        "hastebin.dev": lambda: requests.post("https://hastebin.dev/documents", data=TXT.encode(), headers={**UA, "Content-Type": "text/plain"}, timeout=25),
        "paste.gg": lambda: requests.post("https://api.paste.gg/v1/pastes", json={"description": "probe", "files": [{"name": "p.txt", "content": {"format": "text", "value": TXT}}]}, headers=h, timeout=25),
        "ix.io": lambda: requests.post("https://ix.io/", data={"f:1": TXT}, headers=UA, timeout=25),
        "paste.centos.org": lambda: requests.post("https://paste.centos.org/", data={"content": TXT, "snippet": "probe"}, headers=UA, timeout=25),
        "paste.debian.net": lambda: requests.post("https://paste.debian.net/", data={"content": TXT, "expire": "31536000", "syntax": "text"}, headers=UA, timeout=25),
        "pastebin.pl": lambda: requests.post("https://pastebin.pl/api/", data={"content": TXT}, headers=UA, timeout=25),
        "pastes.io": lambda: requests.post("https://pastes.io/", data={"content": TXT, "title": "probe"}, headers=UA, timeout=25),
        "dpaste.org": lambda: requests.post("https://dpaste.org/api/", data={"content": TXT, "format": "url"}, headers=UA, timeout=25),
        "0x0.st": lambda: requests.post("https://0x0.st", files={"file": ("probe.txt", TXT.encode())}, headers=UA, timeout=25),
        "termbin.com": lambda: requests.get("https://termbin.com", headers=UA, timeout=20),
        "haste.xyz": lambda: requests.post("https://haste.xyz/documents", data=TXT.encode(), headers={**UA, "Content-Type": "text/plain"}, timeout=20),
        "paste.myst.rs": lambda: requests.post("https://paste.myst.rs/api/v2/paste", json={"title": "probe", "content": TXT}, headers=h, timeout=25),
        "telegra.ph": lambda: requests.get("https://telegra.ph/", headers=UA, timeout=20),
        "graph.org": lambda: requests.get("https://graph.org/", headers=UA, timeout=20),
        "rentry.co": lambda: requests.get("https://rentry.co/", headers=UA, timeout=20),
        "glanote.com": lambda: requests.get("https://glanote.com/", headers=UA, timeout=20),
        "paste.c-net.org": lambda: requests.post("https://paste.c-net.org/", data=TXT.encode(), headers={**UA, "Content-Type": "text/plain"}, timeout=25),
    }


def main():
    out = {"probed_at": now(), "results": []}
    for name, fn in build_tests().items():
        t0 = time.time()
        rec = {"name": name, "at": now()}
        try:
            r = fn()
            u = extract_url(r)
            rec.update({
                "status": r.status_code,
                "url": u,
                "likely_ok": bool(200 <= r.status_code < 300 and u and name not in ("telegra.ph", "graph.org", "rentry.co", "glanote.com", "termbin.com")),
                "snippet": (r.text or "")[:180].replace("\n", " "),
                "ms": int((time.time() - t0) * 1000),
            })
        except Exception as e:
            rec.update({"status": None, "error": str(e)[:180], "ms": int((time.time() - t0) * 1000)})
        out["results"].append(rec)
        print("[probe] %s status=%s ok=%s url=%s %s" % (
            name, rec.get("status"), rec.get("likely_ok"), rec.get("url", ""), rec.get("error", "")), flush=True)
        time.sleep(0.4)
    path = os.path.join(ROOT, "state", "probe_results.json")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    json.dump(out, open(path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("[probe] wrote %s" % path, flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
