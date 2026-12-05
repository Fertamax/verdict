"""WS validation final pass (2026-12-06): BONK/RAY/QI re-run with
fixed transport handling + fresh sample re-evaluated from the
launch-time scan mints (GT pool-list endpoints unreliable at
run time, so the fresh set comes from launch-time-results.json)."""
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
        "dev_reason": reasons.get("dev_already_sold"),
        "liquidity_reason": reasons.get("liquidity"),
        "holder_count_reason": reasons.get("holder_count"),
        "reserve_in_usd": entry.get("reserve_in_usd"),
        "total_holders": holders.get("total_holders"),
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


def run_one(name, mint, group, results):
    t0 = time.time()
    try:
        pool = srv._top_pool(srv._token_pools(mint))
        entry = srv.evaluate_pool(pool, mint)
        rec = rec_of(name, mint, group, entry, t0)
    except Exception as e:
        rec = {"name": name, "mint": mint, "group": group,
               "error": f"{type(e).__name__}: {e}",
               "traceback": traceback.format_exc()[-600:],
               "elapsed_s": round(time.time() - t0, 1)}
    results.append(rec)
    print(f'{group} {name}: {rec.get("verdict")} '
          f'crit={rec.get("critical_fails")} '
          f'demoted={rec.get("dev_exit_demoted")} '
          f'fresh={rec.get("fresh_wallet_share")} '
          f'funder={rec.get("same_funder_cluster")} '
          f'({rec["elapsed_s"]}s)', flush=True)
    with open(f"{OUT}/final-results.json", "w") as f:
        json.dump(results, f, indent=1)


def main():
    results = []
    for name, mint in (
            ("BONK", "DezXAZ8z7PnrnRJjz3wXBoRgixCa6xjnB7YaB1pPB263"),
            ("RAY", "4k3Dyjzvzp8eMZWUXbBCjEvwSkkk59S5iCNLY3QrkX6R"),
            ("QI", "9xtn8md2dUVnbweTHaVGAD2TyNUayHDKHugv6H9npump")):
        run_one(name, mint, "rerun-final", results)

    lt = json.load(open(
        "sample_output/launch_time_2026-12-06/launch-time-results.json"))
    picked = ([r for r in lt if r["verdict"] == "pass"][:2]
              + [r for r in lt if r["verdict"] == "warn"][:4]
              + [r for r in lt if r["verdict"] == "fail"][:6])
    for r in picked:
        run_one(r["symbol"], r["mint"], "fresh31", results)

    fresh = [r for r in results if r["group"] == "fresh31"]
    print("FRESH31:", {v: sum(1 for r in fresh if r.get("verdict") == v)
                        for v in ("pass", "warn", "fail")},
          "errors:", sum(1 for r in fresh if r.get("error")))
    print("DONE")


if __name__ == "__main__":
    main()
