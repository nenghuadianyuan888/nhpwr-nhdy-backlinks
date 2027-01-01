#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""合并分片 artifact 到 state/<platform>.json，按目标文章排重。"""
import argparse
import datetime
import glob
import json
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def now():
    return datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8))).isoformat(timespec="seconds")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--platform", required=True)
    ap.add_argument("--artifacts", default="_artifacts")
    ap.add_argument("--target", type=int, default=10000)
    args = ap.parse_args()
    outdir = os.path.join(ROOT, "state")
    os.makedirs(outdir, exist_ok=True)
    state_path = os.path.join(outdir, "%s.json" % args.platform)
    if os.path.exists(state_path):
        try:
            st = json.load(open(state_path, encoding="utf-8"))
        except Exception:
            st = {"platform": args.platform, "target": args.target, "records": []}
    else:
        st = {"platform": args.platform, "target": args.target, "records": []}
    existing = {r.get("target") for r in st.get("records", []) if r.get("target")}
    added = 0
    skipped = 0
    files = sorted(glob.glob(os.path.join(ROOT, args.artifacts, "**", "*.json"), recursive=True))
    for fp in files:
        try:
            d = json.load(open(fp, encoding="utf-8"))
        except Exception:
            continue
        if not isinstance(d, dict) or d.get("platform") != args.platform:
            continue
        for r in d.get("records", []):
            t = r.get("target")
            if not t or t in existing:
                skipped += 1
                continue
            existing.add(t)
            st.setdefault("records", []).append(r)
            added += 1
    st["platform"] = args.platform
    st["target"] = args.target
    st["updated_at"] = now()
    recs = st.get("records", [])
    st["total"] = len(recs)
    st["by_site"] = {
        "nh": sum(1 for r in recs if r.get("site") == "nh"),
        "dy": sum(1 for r in recs if r.get("site") == "dy"),
    }
    tmp = state_path + ".tmp"
    json.dump(st, open(tmp, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    os.replace(tmp, state_path)
    print("[merge] %s: +%s skipped=%s total=%s/%s (%s) files=%s" % (
        args.platform, added, skipped, len(recs), args.target, st["by_site"], len(files)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
