"""WS validation follow-up (2026-12-06): re-run errored BONK/RAY
+ QI with full reasons (post IncompleteRead fix), then a fresh
trenches sample of 12 with the 31-rule build."""
import json, sys, time, traceback
sys.path.insert(0, ".")
sys.path.insert(0, "web")
import server as srv

OUT = "sample_output/ws_validation_2026-12-06"


def rec_of(name, mint, group, entry, t0):
    rules = {r["rule"]: r["status"] for r in entry.get("rules", [])}
    reasons = {r["rule"]: r["reason"] for r in entry.get("rules", [])}
    holders = entry.get("holders") or {}
    return {
        "name": name, "mint": mint, "group": group,
        "symbol": entry.get("symbol"),
        "verdict": entry.get("verdict"),
        "counts": srv._counts(entry),
        "critical_fails": entry.get("critical_fails"),
        "dev_exit_demoted": entry.get("dev_exit_demoted"),
        "dev_already_sold": rules.get("dev_already_sold"),
        "dev_reason": reasons.get("dev_already_sold"),
        "bundle_still_held": rules.get("bundle_still_held"),
        "bundle_reason": reasons.get("bundle_still_held"),
        "fresh_wallet_share": rules.get("fresh_wallet_share"),
        "fresh_reason": reasons.get("fresh_wallet_share"),
        "same_funder_cluster": rules.get("same_funder_cluster"),
        "funder_reason": reasons.get("same_funder_cluster"),
        "top10_reason": reasons.get("top10_holders"),
        "cohorts": holders.get("cohorts"),
        "top10_ex_infra_pct": holders.get("top10_ex_infra_pct"),
        "cluster": entry.get("cluster"),
        "launchpad": entry.get("launchpad"),
        "rules": rules,
        "elapsed_s": round(time.time() - t0, 1),
    }


def save(results):
    with open(f"{OUT}/followup-results.json", "w") as f:
        json.dump(results, f, indent=1)


def main():
    results = []
    rerun = {
        "BONK": "DezXAZ8z7PnrnRJjz3wXBoRgixCa6xjnB7YaB1pPB263",
        "RAY": "4k3Dyjzvzp8eMZWUXbBCjEvwSkkk59S5iCNLY3QrkX6R",
        "QI": "9xtn8md2dUVnbweTHaVGAD2TyNUayHDKHugv6H9npump",
    }
    for name, mint in rerun.items():
        t0 = time.time()
        try:
            pool = srv._top_pool(srv._token_pools(mint))
            entry = srv.evaluate_pool(pool, mint)
            rec = rec_of(name, mint, "rerun", entry, t0)
        except Exception as e:
            rec = {"name": name, "mint": mint, "group": "rerun",
                   "error": f"{type(e).__name__}: {e}",
                   "traceback": traceback.format_exc()[-600:],
                   "elapsed_s": round(time.time() - t0, 1)}
        results.append(rec)
        print(f'rerun {name}: {rec.get("verdict")} '
              f'crit={rec.get("critical_fails")} '
              f'demoted={rec.get("dev_exit_demoted")} '
              f'fresh={rec.get("fresh_wallet_share")} '
              f'funder={rec.get("same_funder_cluster")} '
              f'({rec["elapsed_s"]}s)', flush=True)
        save(results)

    seen = {r["mint"] for r in results}
    prior = json.load(open(f"{OUT}/validation-results.json"))
    seen |= {r["mint"] for r in prior}
    sources = []
    for label, fn in (("trending-p1", lambda: srv._client.trending_pools()),
                      ("trending-p2", lambda: srv._client.trending_pools(page=2)),
                      ("new-p1", lambda: srv._client.new_pools())):
        try:
            pools = fn()
            print(label, "pools:", len(pools), flush=True)
            sources.append((label, pools))
        except Exception as e:
            print(label, "failed", type(e).__name__, e, flush=True)
    n = 0
    for src, pools in sources:
        for pool in pools:
            if n >= 12:
                break
            addr = srv._base_token_address(pool)
            if not addr or addr in seen:
                continue
            seen.add(addr)
            t0 = time.time()
            try:
                entry = srv.evaluate_pool(pool, addr)
                rec = rec_of(entry.get("symbol") or addr[:6], addr,
                             f"fresh-{src}", entry, t0)
            except Exception as e:
                rec = {"name": addr[:8], "mint": addr,
                       "group": f"fresh-{src}",
                       "error": f"{type(e).__name__}: {e}",
                       "elapsed_s": round(time.time() - t0, 1)}
            results.append(rec)
            n += 1
            print(f'fresh {src} {rec.get("name")}: '
                  f'{rec.get("verdict")} '
                  f'crit={rec.get("critical_fails")} '
                  f'fresh={rec.get("fresh_wallet_share")} '
                  f'funder={rec.get("same_funder_cluster")} '
                  f'({rec["elapsed_s"]}s)', flush=True)
            save(results)
    fresh = [r for r in results if r["group"].startswith("fresh")]
    print("FRESH:", {v: sum(1 for r in fresh if r.get("verdict") == v)
                      for v in ("pass", "warn", "fail")},
          "errors:", sum(1 for r in fresh if r.get("error")))
    print("DONE")


if __name__ == "__main__":
    main()
