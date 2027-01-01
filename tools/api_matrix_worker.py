#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""双站公开 API 外链矩阵分片发布器：nh.nhpwr.com / dy.nhpwr.com。

每个平台目标 10,000 条（两站各 5,000 条）。矩阵分片按 shard 前半 nh、后半 dy，
并按 state/<platform>.json 已用目标文章排重，支持断点续跑与补量。
"""
import argparse
import datetime
import json
import os
import random
import re
import sys
import time

import requests

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/126.0 Safari/537.36"}
SITE_HOSTS = {"nh": "nh.nhpwr.com", "dy": "dy.nhpwr.com"}
INTRO = [
    "围绕%s，工程上需要结合供电距离、负载功率、末端允许电压与线路压降核算系统方案。",
    "%s属于直流远供与远距离供电系统选型中的常见问题，应按现场工况匹配局端机、远端机与线缆截面。",
    "针对%s，通常需要同时核对额定输出电压、负载电流、转换效率与长期运行保护配置。",
]
TIPS = [
    "工程要点：按线路长度与负载电流计算压降，预留 15%～20% 功率余量；核对局端机输出电压、远端机输入范围、隔离耐压与防雷保护，并检查端子紧固与散热条件。",
    "选型建议：先确认供电距离、负载类型与末端设备电压，再匹配 DC400V/750V/800V/1000V 直流远供方案；连续运行时按环境温度降额，并预留远程监控接口。",
    "维护建议：定期检查线缆接头、绝缘电阻与接地状态，清理设备风道；出现欠压或过流报警时先排查线路压降、负载短路与远端机保护动作。",
]


class FloodWait(RuntimeError):
    def __init__(self, wait):
        super().__init__("FLOOD_WAIT_%s" % wait)
        self.wait = wait


class RateLimited(RuntimeError):
    pass


def now():
    return datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8))).isoformat(timespec="seconds")


def log(msg):
    print("[%s] %s" % (now(), msg), flush=True)


def load_site(key):
    return json.load(open(os.path.join(ROOT, "data", "pool_%s.json" % key), encoding="utf-8"))


def load_state(platform):
    p = os.path.join(ROOT, "state", "%s.json" % platform)
    if os.path.exists(p):
        try:
            return json.load(open(p, encoding="utf-8"))
        except Exception:
            pass
    return {"platform": platform, "target": 10000, "records": []}


def build_doc(site, item, rnd):
    kw = item["kw"]
    title = (item["title"] or kw)[:128]
    summary = (item.get("summary") or "").strip()
    art_url = item["url"]
    base = site["base"].rstrip("/") + "/"
    prods = site.get("products") or []
    prod = rnd.choice(prods) if prods else {"name": "产品中心", "url": base + "#products"}
    p1 = (summary + " " + rnd.choice(INTRO) % kw).strip()
    # tuple = (anchor, href)
    blocks = [
        [p1],
        ["关联技术原文：", (title[:40], art_url), "；技术文章栏目：", ("技术资料中心", site["hub"])],
        ["相关产品与方案：", (prod["name"], prod["url"]), "；姐妹站：", (site["sibling_name"], site["sibling"])],
        [rnd.choice(TIPS)],
        ["官网首页：", (site["name"], base)],
    ]
    return {"title": title, "kw": kw, "article": art_url, "blocks": blocks}


def to_markdown(doc):
    out = ["# " + doc["title"], ""]
    for b in doc["blocks"]:
        buf = []
        for s in b:
            buf.append("[%s](%s)" % (s[0], s[1]) if isinstance(s, tuple) else s)
        out.append("".join(buf))
        out.append("")
    return "\n".join(out).strip() + "\n"


def to_telegraph(doc):
    nodes = []
    for b in doc["blocks"]:
        ch = []
        for s in b:
            if isinstance(s, tuple):
                ch.append({"tag": "a", "attrs": {"href": s[1]}, "children": [s[0]]})
            else:
                ch.append(s)
        nodes.append({"tag": "p", "children": ch})
    return nodes


def api_tg(platform, site, title, content, token=None):
    api = "https://api.telegra.ph" if platform == "telegraph" else "https://api.graph.org"
    if token is None:
        r = requests.get(api + "/createAccount", params={
            "short_name": "%s_nhdy" % platform[:10],
            "author_name": site["name"][:64]}, headers=UA, timeout=25)
        try:
            j = r.json()
        except Exception:
            raise RuntimeError("createAccount HTTP %s: %s" % (r.status_code, r.text[:120]))
        if not j.get("ok"):
            s = str(j)
            if "FLOOD_WAIT" in s:
                m = re.search(r"FLOOD_WAIT_(\d+)", s)
                raise FloodWait(int(m.group(1)) if m else 60)
            raise RuntimeError("createAccount failed: %s" % s[:200])
        return ("ACCOUNT", j["result"]["access_token"])
    r = requests.post(api + "/createPage", data={
        "access_token": token,
        "title": title[:128],
        "author_name": site["name"][:64],
        "content": json.dumps(content, ensure_ascii=False),
        "return_content": "true",
    }, headers=UA, timeout=30)
    try:
        j = r.json()
    except Exception:
        raise RuntimeError("createPage HTTP %s: %s" % (r.status_code, r.text[:120]))
    if j.get("ok"):
        return j["result"]["url"]
    s = str(j)
    if "FLOOD_WAIT" in s:
        m = re.search(r"FLOOD_WAIT_(\d+)", s)
        raise FloodWait(int(m.group(1)) if m else 60)
    raise RuntimeError("createPage failed: %s" % s[:200])


def publish_once(platform, site, doc, ctx):
    md = to_markdown(doc)
    if platform in ("telegraph", "graphorg"):
        if ctx.get("token") is None or ctx.get("uses", 0) >= 25:
            tag, tok = api_tg(platform, site, doc["title"], to_telegraph(doc), None)
            ctx["token"] = tok
            ctx["uses"] = 0
        try:
            u = api_tg(platform, site, doc["title"], to_telegraph(doc), ctx["token"])
            ctx["uses"] = ctx.get("uses", 0) + 1
            return u
        except FloodWait as e:
            if e.wait > 60:
                ctx["token"] = None
                ctx["uses"] = 0
                tag, tok = api_tg(platform, site, doc["title"], to_telegraph(doc), None)
                ctx["token"] = tok
                u = api_tg(platform, site, doc["title"], to_telegraph(doc), ctx["token"])
                ctx["uses"] = 1
                return u
            time.sleep(e.wait + 2)
            u = api_tg(platform, site, doc["title"], to_telegraph(doc), ctx["token"])
            ctx["uses"] = ctx.get("uses", 0) + 1
            return u
    if platform == "dpaste":
        r = requests.post("https://dpaste.com/api/v2/", data={
            "content": md, "expiry_days": "365", "syntax": "text"}, headers=UA, timeout=30)
        if r.status_code == 429:
            raise RateLimited("dpaste 429")
        if r.status_code != 201:
            raise RuntimeError("dpaste HTTP %s: %s" % (r.status_code, r.text[:160]))
        u = (r.headers.get("location") or r.text or "").strip()
        m = re.search(r"https://dpaste\.com/\S+", u)
        if not m:
            raise RuntimeError("dpaste no url: %s" % u[:120])
        return m.group(0)
    if platform == "envs":
        r = requests.post("https://envs.sh", files={
            "file": ("nhdy.txt", md.encode("utf-8"), "text/plain")}, headers=UA, timeout=30)
        if r.status_code in (429, 503):
            raise RateLimited("envs HTTP %s" % r.status_code)
        u = (r.text or "").strip()
        if r.status_code not in (200, 201) or not u.startswith("http"):
            raise RuntimeError("envs HTTP %s: %s" % (r.status_code, u[:120]))
        return u
    if platform == "pasters":
        r = requests.post("https://paste.rs/", data=md.encode("utf-8"),
                          headers={**UA, "Content-Type": "text/plain"}, timeout=30)
        if r.status_code == 429:
            raise RateLimited("paste.rs 429")
        u = (r.text or "").strip()
        if r.status_code not in (200, 201) or not u.startswith("http"):
            raise RuntimeError("paste.rs HTTP %s: %s" % (r.status_code, u[:120]))
        return u
    if platform == "hastebin":
        r = requests.post("https://hastebin.dev/documents", data=md.encode("utf-8"),
                          headers={**UA, "Content-Type": "text/plain"}, timeout=30)
        if r.status_code == 429:
            raise RateLimited("hastebin 429")
        if r.status_code not in (200, 201):
            raise RuntimeError("hastebin HTTP %s: %s" % (r.status_code, r.text[:120]))
        try:
            key = r.json().get("key")
        except Exception:
            key = None
        if not key:
            raise RuntimeError("hastebin no key: %s" % r.text[:120])
        return "https://hastebin.dev/raw/" + key
    if platform == "glanote":
        r = requests.post("https://glanote.com/api/articles", json={
            "title": doc["title"], "content": md},
            headers={**UA, "Content-Type": "application/json"}, timeout=40)
        if r.status_code == 429:
            raise RateLimited("glanote 429")
        if r.status_code not in (200, 201):
            raise RuntimeError("glanote HTTP %s: %s" % (r.status_code, r.text[:160]))
        j = r.json()

        def find_url(o):
            if isinstance(o, dict):
                for k, v in o.items():
                    if k == "url" and isinstance(v, str) and v.startswith("http"):
                        return v
                    u = find_url(v)
                    if u:
                        return u
            elif isinstance(o, list):
                for v in o:
                    u = find_url(v)
                    if u:
                        return u
            return None

        u = find_url(j)
        if not u:
            raise RuntimeError("glanote no url: %s" % str(j)[:160])
        return u
    if platform == "rentry":
        s = requests.Session()
        s.headers.update(UA)
        host = "https://rentry.co"
        r0 = s.get(host + "/", timeout=25)
        csrf = s.cookies.get("csrftoken") or ""
        if not csrf:
            m = re.search(r'name="csrfmiddlewaretoken" value="([^"]+)"', r0.text or "")
            csrf = m.group(1) if m else ""
        if not csrf:
            raise RateLimited("rentry csrf not found HTTP %s" % r0.status_code)
        slug = "nhdy-%s-%s" % (site["key"], random.randint(10 ** 7, 10 ** 8 - 1))
        code = "nhdy%d" % random.randint(100000, 999999)
        hdr = {"Referer": host + "/", "Origin": host, "X-CSRFToken": csrf}
        payload = {"csrfmiddlewaretoken": csrf, "url": slug, "edit_code": code, "text": md}
        r = s.post(host + "/api/new", json=payload, headers=hdr, timeout=30)
        try:
            j = r.json()
        except Exception:
            j = None
        if j and (str(j.get("status")) in ("200", "201") or j.get("url")):
            return j.get("url") or ("%s/%s" % (host, slug))
        if r.status_code == 429:
            raise RateLimited("rentry 429")
        r2 = s.post(host + "/api/new", data=payload, headers=hdr, timeout=30)
        try:
            j2 = r2.json()
        except Exception:
            j2 = None
        if j2 and (str(j2.get("status")) in ("200", "201") or j2.get("url")):
            return j2.get("url") or ("%s/%s" % (host, slug))
        raise RuntimeError("rentry failed json=%s form=%s" % (str(j)[:100], (r2.text or "")[:100]))
    raise RuntimeError("unsupported platform %s" % platform)


def verify(url, host, attempts=3):
    for i in range(attempts):
        try:
            r = requests.get(url, headers=UA, timeout=30)
            if r.status_code == 200 and host.lower() in (r.text or "").lower():
                return True
            if r.status_code in (404, 410):
                return False
        except Exception:
            pass
        time.sleep(1 + i)
    return False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--platform", required=True,
                    choices=["telegraph", "graphorg", "dpaste", "envs", "pasters", "hastebin", "glanote", "rentry"])
    ap.add_argument("--shard", type=int, required=True)
    ap.add_argument("--shards", type=int, default=20)
    ap.add_argument("--per-shard", type=int, default=500)
    ap.add_argument("--per-shard-nh", type=int, default=None)
    ap.add_argument("--per-shard-dy", type=int, default=None)
    ap.add_argument("--site-target", type=int, default=5000)
    ap.add_argument("--delay", type=float, default=None)
    args = ap.parse_args()
    if args.shards % 2 != 0 or args.shards < 2:
        raise SystemExit("shards must be even >= 2")
    half = args.shards // 2
    if args.shard < 1 or args.shard > args.shards:
        raise SystemExit("bad shard")
    if args.shard <= half:
        site_key = "nh"
        local_shard = args.shard
    else:
        site_key = "dy"
        local_shard = args.shard - half
    per_shard = args.per_shard
    if site_key == "nh" and args.per_shard_nh is not None:
        per_shard = args.per_shard_nh
    if site_key == "dy" and args.per_shard_dy is not None:
        per_shard = args.per_shard_dy
    site = load_site(site_key)
    pool = site["kw_pool"]
    state = load_state(args.platform)
    records_all = state.get("records", [])
    used = {r.get("target") for r in records_all if r.get("target")}
    site_used = sum(1 for r in records_all if r.get("site") == site_key and r.get("target"))
    unused = [x for x in pool if x.get("url") not in used]
    remaining_site = max(0, args.site_target - site_used)
    start = (local_shard - 1) * per_shard
    chosen = unused[start:start + per_shard]
    chosen = chosen[:remaining_site]
    log("start platform=%s site=%s shard=%s/%s per_shard=%s site_used=%s/%s selected=%s" % (
        args.platform, site_key, args.shard, args.shards, per_shard, site_used, args.site_target, len(chosen)))
    rnd = random.Random(20270101 + args.shard * 131 + sum(map(ord, args.platform)))
    delay = args.delay
    if delay is None:
        if args.platform in ("telegraph", "graphorg"):
            delay = 0.6
        elif args.platform in ("glanote", "rentry"):
            delay = 1.0
        else:
            delay = 0.08
    ctx = {"token": None, "uses": 0}
    records = []
    errors = []
    consec_fail = 0
    max_consec = {"telegraph": 25, "graphorg": 25, "glanote": 2, "rentry": 2}.get(args.platform, 12)
    for i, item in enumerate(chosen):
        doc = build_doc(site, item, rnd)
        try:
            url = publish_once(args.platform, site, doc, ctx)
            if not verify(url, SITE_HOSTS[site_key]):
                raise RuntimeError("verify failed: %s" % url)
            records.append({
                "platform": args.platform, "site": site_key, "target": item["url"],
                "url": url, "title": doc["title"], "kw": item["kw"],
                "verified": True, "at": now(), "shard": args.shard,
            })
            consec_fail = 0
            if len(records) % 10 == 0 or len(records) == 1:
                log("progress %s %s %s/%s ok=%s" % (
                    args.platform, site_key, i + 1, len(chosen), len(records)))
        except RateLimited as e:
            consec_fail += 1
            errors.append({"item": item["url"], "err": str(e)[:160], "at": now()})
            log("rate limited %s: %s" % (args.platform, str(e)[:120]))
            if consec_fail >= max_consec:
                log("abort after consecutive rate limits")
                break
        except Exception as e:
            consec_fail += 1
            errors.append({"item": item["url"], "err": str(e)[:160], "at": now()})
            if consec_fail <= 3 or consec_fail % 10 == 0:
                log("ERR %s #%s: %s" % (args.platform, i + 1, str(e)[:160]))
            if consec_fail >= max_consec:
                log("abort after %s consecutive failures" % consec_fail)
                break
        time.sleep(delay)
    out = {
        "platform": args.platform, "site": site_key, "shard": args.shard,
        "shards": args.shards, "per_shard": args.per_shard, "at": now(),
        "records": records, "errors": errors[:100],
    }
    outdir = os.path.join(ROOT, "results", "shards")
    os.makedirs(outdir, exist_ok=True)
    outpath = os.path.join(outdir, "%s_%s.json" % (args.platform, args.shard))
    json.dump(out, open(outpath, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    log("done platform=%s shard=%s ok=%s errors=%s" % (args.platform, args.shard, len(records), len(errors)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
