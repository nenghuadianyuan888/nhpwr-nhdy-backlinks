#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""云主机常驻调度：检查 state 进度，串行补发每个 API 平台（每平台总量 10000，nh/dy 各 5000）。

- 仅当没有 in_progress/queued 的 api-* workflow 时派发下一波，避免重复占坑。
- 高吞吐平台每次最多 500/站/分片；glanote/rentry 按冷却间隔小批慢跑。
"""
import datetime
import json
import math
import os
import subprocess
import sys
import time

REPO = os.environ.get("BACKLINK_REPO", "nenghuadianyuan888/nhpwr-nhdy-backlinks")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DISPATCH_TIMES = os.path.join(ROOT, "backend", "dispatch_times.json")
TARGET_PER_SITE = 5000
PLATFORM_ORDER = ["telegraph", "graphorg", "dpaste", "envs", "pasters", "hastebin", "glanote", "rentry"]
SLOW = {
    "glanote": {"per_shard_cap": 8, "interval": 3600},
    "rentry": {"per_shard_cap": 4, "interval": 1800},
}


def now_ts():
    return time.time()


def log(msg):
    ts = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8))).strftime("%Y-%m-%d %H:%M:%S")
    print("[%s] %s" % (ts, msg), flush=True)


def run(cmd, cwd=None, check=True):
    p = subprocess.run(cmd, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    if check and p.returncode != 0:
        raise RuntimeError("cmd failed %s: %s" % (" ".join(cmd), p.stdout[-500:]))
    return p.stdout


def pull_state():
    try:
        run(["git", "fetch", "origin", "main", "-q"], cwd=ROOT)
        run(["git", "reset", "--hard", "origin/main", "-q"], cwd=ROOT)
    except Exception as e:
        log("pull_state warning: %s" % str(e)[:200])


def load_counts(platform):
    p = os.path.join(ROOT, "state", "%s.json" % platform)
    if not os.path.exists(p):
        return {"nh": 0, "dy": 0, "total": 0}
    try:
        d = json.load(open(p, encoding="utf-8"))
    except Exception:
        return {"nh": 0, "dy": 0, "total": 0}
    recs = d.get("records", [])
    return {
        "nh": sum(1 for r in recs if r.get("site") == "nh"),
        "dy": sum(1 for r in recs if r.get("site") == "dy"),
        "total": len(recs),
    }


def active_api_runs():
    try:
        out = run(["gh", "api", "repos/%s/actions/runs?per_page=50" % REPO])
        data = json.loads(out)
        active = []
        for r in data.get("workflow_runs", []):
            if r.get("status") in ("in_progress", "queued", "waiting", "requested", "pending"):
                title = r.get("display_title") or r.get("name") or ""
                wfname = r.get("name") or ""
                if title.startswith("api-") or wfname == "API backlinks wave":
                    active.append({"title": title or wfname, "status": r.get("status"), "id": r.get("id"), "html_url": r.get("html_url")})
        return active
    except Exception as e:
        log("active_api_runs warning: %s" % str(e)[:200])
        return []


def load_times():
    if os.path.exists(DISPATCH_TIMES):
        try:
            return json.load(open(DISPATCH_TIMES, encoding="utf-8"))
        except Exception:
            pass
    return {}


def save_times(d):
    os.makedirs(os.path.dirname(DISPATCH_TIMES), exist_ok=True)
    tmp = DISPATCH_TIMES + ".tmp"
    json.dump(d, open(tmp, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    os.replace(tmp, DISPATCH_TIMES)


def dispatch(platform, per_nh, per_dy):
    cmd = ["gh", "workflow", "run", "publish-wave.yml", "-R", REPO,
           "-f", "platform=%s" % platform,
           "-f", "per_shard=500",
           "-f", "per_shard_nh=%d" % per_nh,
           "-f", "per_shard_dy=%d" % per_dy]
    out = run(cmd, cwd=ROOT)
    log("dispatched %s per_shard_nh=%s per_shard_dy=%s %s" % (platform, per_nh, per_dy, out.strip()[:120]))


def main():
    log("dispatcher start repo=%s root=%s" % (REPO, ROOT))
    while True:
        try:
            pull_state()
            active = active_api_runs()
            if active:
                log("active run: %s (%s), wait..." % (active[0]["title"], active[0]["status"]))
                time.sleep(45)
                continue
            times = load_times()
            dispatched_any = False
            for platform in PLATFORM_ORDER:
                c = load_counts(platform)
                if c["total"] >= TARGET_PER_SITE * 2:
                    continue
                slow_cfg = SLOW.get(platform)
                if slow_cfg:
                    last = float(times.get(platform, 0) or 0)
                    if now_ts() - last < slow_cfg["interval"]:
                        continue
                miss_nh = max(0, TARGET_PER_SITE - c["nh"])
                miss_dy = max(0, TARGET_PER_SITE - c["dy"])
                if miss_nh <= 0 and miss_dy <= 0:
                    continue
                if slow_cfg:
                    cap = slow_cfg["per_shard_cap"]
                    per_nh = min(cap, int(math.ceil(miss_nh / 10.0))) if miss_nh > 0 else 0
                    per_dy = min(cap, int(math.ceil(miss_dy / 10.0))) if miss_dy > 0 else 0
                else:
                    per_nh = int(math.ceil(miss_nh / 10.0)) if miss_nh > 0 else 0
                    per_dy = int(math.ceil(miss_dy / 10.0)) if miss_dy > 0 else 0
                per_nh = max(0, min(500, per_nh))
                per_dy = max(0, min(500, per_dy))
                dispatch(platform, per_nh, per_dy)
                times[platform] = now_ts()
                save_times(times)
                dispatched_any = True
                time.sleep(30)
                break
            if not dispatched_any:
                log("all platforms complete or cooling down; sleep 120s")
                time.sleep(120)
            else:
                time.sleep(15)
        except Exception as e:
            log("loop error: %s" % str(e)[:300])
            time.sleep(60)
    return 0


if __name__ == "__main__":
    sys.exit(main())
