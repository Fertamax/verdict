"""WS validation (2026-12-06): backtest rugs/survivors + named
dev-exit cases + fresh trenches sample, 31-rule build with
hidden-wallet rules 30-31 and curated exchange labels."""
import json, sys, time, traceback
sys.path.insert(0, ".")
sys.path.insert(0, "web")
import server as srv

RUGS = {
 "LIBRA": "Bo9jh3wsmcC2AjakLWzNmKJ3SgtZmXEcSaW7L2FAvUsU",
 "HAWK": "HAWKThXRcNL9ZGZKqgUXLm4W8tnRZ7U6MVdEepSutj34",
 "MELANIA": "FUAfBo2jgks6gB4Z4LfZkqSZgzNucisEHqnNebaRxM1P",
 "ENRON": "BktHEAc2WS8TQi2vmavn1rA4L1WJuwF3Vkk3DnwwARti",
 "CAR": "7oBYdEhV4GkXC19ZfgAvXpJWp2Rn9pm1Bx2cVNxFpump",
 "COIN": "HC6UKTDKBPQD1rwz7QJUSe29kgp5Q9bHH58bHm3tUnkx",
 "AnthropicAI": "5YrGXjEy7Pv6enymNiGjMUdepjuxeFcqrunjzSZWpump",
 "BLOB": "6SMAHQCHSeZZ3iktzJwXUWDeY5iczaKETbPgJ1YmkVS",
 "HEHE": "kGoPSoTUFezEEbQEAb6XFPX8qZ2jHgm5a2zCutapump",
 "WRAPPED": "DRhnDVCHVKVjqgrRaBBqxMBWKcxPrsigkWwJZvmdpny2",
}
SURVIVORS = {
 "BONK": "DezXAZ8z7PnrnRJjz3wXBoRgixCa6xjnB7YaB1pPB263",
 "WIF": "EKpQGSJtjMFqKZ9KQanSqYXRcF8fBopzLHYxdM65zcjm",
 "JUP": "JUPyiwrYJFskUPiHa7hkeR8VUtAeFoSYbKedZNsDvCN",
 "RAY": "4k3Dyjzvzp8eMZWUXbBCjEvwSkkk59S5iCNLY3QrkX6R",
 "ORCA": "orcaEKTdK7LKz57vaAYr9QeNsVEPfiu6QeMU1kektZE",
 "PYTH": "HZ1JovNiVvGrGNiiYvEozEVgZ58xaU3RKwX8eACQBCt3",
 "JTO": "jtojtomepa8beP8AuQc6eXt5FriJwfFMwQx2v2f9mCL",
 "POPCAT": "7GCihgDB8fe6KNjn2MYtkzZcRjQy3t9GHdC8uHYmW2hr",
 "MEW": "MEW1gQWJ3nEXg2qgERiKu7FAFj79PHvQVREQUzScPP5",
 "USDC": "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v",
 "USDT": "Es9vMFrzaCERmJfrF4H2FYD4KCoNkY11McCe8BenwNYB",
 "wSOL": "So11111111111111111111111111111111111111112",
}
NAMED = {
 "QI": "9xtn8md2dUVnbweTHaVGAD2TyNUayHDKHugv6H9npump",
 "ACT": "GJAFwWjJ3vnTsrQVabjBVK2TYB1YtRCQXRDfDgUnpump",
 "Suzy": "HLXa8TgMpY2Q3FCHDRHuYteAgF12H2aeSeweSr72pump",
 "ANSEM": "9cRCn9rGT8V2imeM2BaKs13yhMEais3ruM3rPvTGpump",
}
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
        "fresh_wallet_share": rules.get("fresh_wallet_share"),
        "fresh_reason": reasons.get("fresh_wallet_share"),
        "same_funder_cluster": rules.get("same_funder_cluster"),
        "funder_reason": reasons.get("same_funder_cluster"),
        "top10_reason": reasons.get("top10_holders"),
        "cohorts": holders.get("cohorts"),
        "top10_ex_infra_pct": holders.get("top10_ex_infra_pct"),
        "cluster": entry.get("cluster"),
        "rules": rules,
        "elapsed_s": round(time.time() - t0, 1),
    }


def run_mints(group, tokens, results):
    for name, mint in tokens.items():
        t0 = time.time()
        try:
            pool = srv._top_pool(srv._token_pools(mint))
            entry = srv.evaluate_pool(pool, mint)
            rec = rec_of(name, mint, group, entry, t0)
        except Exception as e:  # keep going, record honestly
            rec = {"name": name, "mint": mint, "group": group,
                   "error": f"{type(e).__name__}: {e}",
                   "traceback": traceback.format_exc()[-400:],
                   "elapsed_s": round(time.time() - t0, 1)}
        results.append(rec)
        print(f'{group} {name}: {rec.get("verdict")} '
              f'crit={rec.get("critical_fails")} '
              f'fresh={rec.get("fresh_wallet_share")} '
              f'funder={rec.get("same_funder_cluster")} '
              f'({rec["elapsed_s"]}s)', flush=True)
        with open(f"{OUT}/validation-results.json", "w") as f:
            json.dump(results, f, indent=1)


def run_fresh(results, target=12):
    seen = {r["mint"] for r in results}
    sources = []
    for label, fn in (("trending-p1", lambda: srv._client.trending_pools()),
                      ("trending-p2", lambda: srv._client.trending_pools(page=2)),
                      ("new-p1", lambda: srv._client.new_pools())):
        try:
            sources.append((label, fn()))
        except Exception as e:
            print(label, "failed", e, flush=True)
    n = 0
    for src, pools in sources:
        for pool in pools:
            if n >= target:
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
            with open(f"{OUT}/validation-results.json", "w") as f:
                json.dump(results, f, indent=1)


def main():
    results = []
    run_mints("rug", RUGS, results)
    run_mints("survivor", SURVIVORS, results)
    run_mints("named", NAMED, results)
    run_fresh(results, target=12)
    for group in ("rug", "survivor", "named"):
        rows = [r for r in results if r["group"] == group]
        print(group.upper() + ":",
              {v: sum(1 for r in rows if r.get("verdict") == v)
               for v in ("pass", "warn", "fail")})
    fresh = [r for r in results if r["group"].startswith("fresh")]
    print("FRESH:", {v: sum(1 for r in fresh if r.get("verdict") == v)
                      for v in ("pass", "warn", "fail")})
    print("DONE")


if __name__ == "__main__":
    main()
