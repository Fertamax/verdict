"""WS1 launch-time validation (2026-12-06): fresh pools, age < 24h.

Testing only: no threshold changes. Scans GeckoTerminal new pools
(pages 1-4) plus trending page 1, keeps pools younger than 24h,
evaluates >=30 tokens with the current 29-rule code, and records
verdict, critical fails, pool age and launchpad per token.

Output: launch-time-results.json in this directory (written
incrementally so a partial run still leaves data).
"""
import json, os, sys, time, traceback
from datetime import datetime, timezone

sys.path.insert(0, ".")
sys.path.insert(0, "web")
import server as srv

OUT = "sample_output/launch_time_2026-12-06"
os.makedirs(OUT, exist_ok=True)
TARGET = 36
MAX_AGE_H = 24.0


def pool_age_h(attrs):
    raw = attrs.get("pool_created_at")
    if not raw:
        return None
    try:
        created = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
        return (datetime.now(timezone.utc) - created).total_seconds() / 3600
    except ValueError:
        return None


def rec_of(addr, src, entry, age_h, t0):
    rules = {r["rule"]: r["status"] for r in entry.get("rules", [])}
    return {
        "name": entry.get("symbol") or addr[:6],
        "mint": addr,
        "source": src,
        "symbol": entry.get("symbol"),
        "verdict": entry.get("verdict"),
        "critical_fails": entry.get("critical_fails"),
        "dev_exit_demoted": entry.get("dev_exit_demoted"),
        "counts": srv._counts(entry),
        "reserve_in_usd": entry.get("reserve_in_usd"),
        "pool_created_at": entry.get("pool_created_at"),
        "pool_age_h": round(age_h, 2) if age_h is not None else None,
        "dex_id": entry.get("dex_id"),
        "launchpad": (entry.get("jupiter") or {}).get("launchpad"),
        "curve_stage": entry.get("curve_stage"),
        "token_type": (entry.get("token_type") or {}).get("label"),
        "rules": rules,
        "fail_rules": [k for k, s in rules.items() if s == "fail"],
        "warn_rules": [k for k, s in rules.items() if s == "warn"],
        "unknown_rules": [k for k, s in rules.items() if s == "unknown"],
        "elapsed_s": round(time.time() - t0, 1),
    }


def main():
    out, seen = [], set()
    sources = []
    for page in (1, 2, 3, 4):
        try:
            sources.append((f"new-p{page}", srv._client.new_pools(page=page)))
        except Exception as e:
            print(f"new p{page} failed", e, flush=True)
    try:
        sources.append(("trending-p1", srv._client.trending_pools()))
    except Exception as e:
        print("trending p1 failed", e, flush=True)

    for src, pools in sources:
        for pool in pools:
            if len(out) >= TARGET:
                break
            attrs = pool.get("attributes") or {}
            addr = srv._base_token_address(pool)
            if not addr or addr in seen:
                continue
            age_h = pool_age_h(attrs)
            if age_h is None or age_h > MAX_AGE_H or age_h < 0:
                continue
            seen.add(addr)
            t0 = time.time()
            try:
                entry = srv.evaluate_pool(pool, addr)
                rec = rec_of(addr, src, entry, age_h, t0)
            except Exception as e:
                rec = {"name": addr[:8], "mint": addr, "source": src,
                       "pool_age_h": round(age_h, 2),
                       "error": f"{type(e).__name__}: {e}",
                       "traceback": traceback.format_exc()[-400:]}
            out.append(rec)
            print(len(out), src, rec.get("name"), rec.get("verdict"),
                  rec.get("critical_fails"), rec.get("error", ""),
                  flush=True)
            json.dump(out, open(f"{OUT}/launch-time-results.json", "w"),
                      indent=1)
    json.dump(out, open(f"{OUT}/launch-time-results.json", "w"), indent=1)

    def dist(rows):
        d = {"pass": 0, "warn": 0, "fail": 0, "error": 0}
        for r in rows:
            key = r.get("verdict") or "error"
            d[key] = d.get(key, 0) + 1
        return d

    print("TOTAL", len(out), dist(out))
    print("DONE")


if __name__ == "__main__":
    main()
