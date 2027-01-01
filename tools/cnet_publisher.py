#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""云主机直连 c-net 发布器（GitHub Actions 出口被 403）：nh/dy 各 5000，总计 10000。"""
import argparse
import datetime
import json
import os
import random
import sys
import time

import requests

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STATE = os.path.join(ROOT, "backend", "cnet_state.json")
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/126.0 Safari/537.36"}
INTRO = [
    "围绕%s，需按供电距离、负载功率与末端允许电压核算直流远供方案与线缆压降。",
    "%s属于直流远供与远距离供电系统选型常见问题，应结合现场工况匹配局端机、远端机与保护配置。",
]
TIPS = [
    "工程要点：按线路长度与电流核算压降，预留 15%～20% 功率余量；核对局端输出电压、远端机输入范围、隔离耐压与防雷保护。",
    "选型建议：确认供电距离、负载类型与末端电压后匹配 DC400V/750V/800V/1000V 方案，连续运行时按环境温度降额并预留远程监控接口。",
]


def now():
    return datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8))).isoformat(timespec="seconds")


def load_state():
    if os.path.exists(STATE):
        try:
            return json.load(open(STATE, encoding="utf-8"))
        except Exception:
            pass
    return {"platform": "cnet", "target": 10000, "records": []}


def save_state(st):
    os.makedirs(os.path.dirname(STATE), exist_ok=True)
    tmp = STATE + ".tmp"
    st["total"] = len(st.get("records", []))
    st["by_site"] = {
        "nh": sum(1 for r in st["records"] if r.get("site") == "nh"),
        "dy": sum(1 for r in st["records"] if r.get("site") == "dy"),
    }
    st["updated_at"] = now()
    json.dump(st, open(tmp, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    os.replace(tmp, STATE)


def build_text(site, item, rnd):
    kw = item["kw"]
    title = item.get("title") or kw
    base = site["base"].rstrip("/") + "/"
    lines = [
        title, "",
        ((item.get("summary") or "") + " " + rnd.choice(INTRO) % kw).strip(), "",
        "关联技术原文：%s" % item["url"],
        "技术文章栏目：%s；产品中心：%s#products" % (site["hub"], site["base"].rstrip("/")),
        "姐妹站：%s（%s）" % (site["sibling"], site["sibling_name"]),
        rnd.choice(TIPS), "",
        "官网首页：%s" % base,
    ]
    return "\n".join(lines) + "\n"


def verify(url, host):
    try:
        r = requests.get(url, headers=UA, timeout=25)
        return r.status_code == 200 and host.lower() in (r.text or "").lower()
    except Exception:
        return False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--batch", type=int, default=100)
    ap.add_argument("--target", type=int, default=10000)
    ap.add_argument("--per-site", type=int, default=5000)
    ap.add_argument("--sleep", type=float, default=1.2)
    ap.add_argument("--interval", type=int, default=600)
    ap.add_argument("--once", action="store_true")
    args = ap.parse_args()
    pools = {k: json.load(open(os.path.join(ROOT, "data", "pool_%s.json" % k), encoding="utf-8")) for k in ("nh", "dy")}
    while True:
        st = load_state()
        recs = st.get("records", [])
        used = {r.get("target") for r in recs if r.get("target")}
        counts = {k: sum(1 for r in recs if r.get("site") == k) for k in ("nh", "dy")}
        if len(recs) >= args.target:
            print("[cnet] target reached %s" % len(recs), flush=True)
            if args.once:
                return 0
            time.sleep(args.interval)
            continue
        rnd = random.Random(int(time.time()))
        ok = 0
        consec_fail = 0
        for _ in range(min(args.batch, args.target - len(recs))):
            # 平衡两站：优先条数较少且未达 5000 的站
            candidates = [k for k in ("nh", "dy") if counts[k] < args.per_site]
            if not candidates:
                break
            site_key = sorted(candidates, key=lambda k: (counts[k], rnd.random()))[0]
            site = pools[site_key]
            item = next((x for x in site["kw_pool"] if x["url"] not in used), None)
            if not item:
                break
            txt = build_text(site, item, rnd)
            try:
                r = requests.post("https://paste.c-net.org/", data=txt.encode("utf-8"),
                                  headers={**UA, "Content-Type": "text/plain"}, timeout=30)
                u = (r.text or "").strip()
                if r.status_code in (200, 201) and u.startswith("http") and verify(u, "%s.nhpwr.com" % site_key):
                    recs.append({
                        "platform": "cnet", "site": site_key, "target": item["url"],
                        "url": u, "title": item["title"], "kw": item["kw"],
                        "verified": True, "at": now(),
                    })
                    used.add(item["url"])
                    counts[site_key] += 1
                    ok += 1
                    consec_fail = 0
                    print("[cnet] OK %s %s total=%s" % (site_key, u, len(recs)), flush=True)
                    if ok % 10 == 0:
                        save_state(st)
                else:
                    consec_fail += 1
                    print("[cnet] ERR HTTP %s %s" % (r.status_code, u[:120]), flush=True)
                    time.sleep(3)
            except Exception as e:
                consec_fail += 1
                print("[cnet] ERR %s" % str(e)[:150], flush=True)
                time.sleep(3)
            if consec_fail >= 6:
                print("[cnet] abort batch after 6 consecutive failures", flush=True)
                break
            time.sleep(args.sleep)
        save_state(st)
        print("[cnet] batch done +%s total=%s counts=%s" % (ok, len(recs), counts), flush=True)
        if args.once:
            return 0
        time.sleep(args.interval)


if __name__ == "__main__":
    sys.exit(main())
