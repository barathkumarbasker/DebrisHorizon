from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path


def score_alerts(
    payload: dict,
    high_km: float = 50.0,
    medium_km: float = 250.0,
    low_km: float = 1000.0,
) -> dict:
    if not (high_km < medium_km <= low_km):
        raise ValueError("Thresholds must satisfy high_km < medium_km <= low_km")

    scored = []
    for a in payload.get("alerts", []):
        d = float(a["min_dist_km"])
        if d < high_km:
            tier = "HIGH"
        elif d < medium_km:
            tier = "MEDIUM"
        elif d <= low_km:
            tier = "LOW"
        else:
            continue
        item = dict(a)
        item["risk_tier"] = tier
        scored.append(item)

    tier_rank = {"HIGH": 0, "MEDIUM": 1, "LOW": 2}
    scored.sort(key=lambda x: (tier_rank[x["risk_tier"]], x["min_dist_km"]))

    counts = Counter(x["risk_tier"] for x in scored)
    max_rel = max((x["rel_speed_km_s"] for x in scored if x["rel_speed_km_s"] >= 0), default=0.0)
    earliest_tca = min((x["tca_utc"] for x in scored), default=None)
    tightest_km = min((x["min_dist_km"] for x in scored), default=None)

    return {
        "thresholds_km": {"high": high_km, "medium": medium_km, "low": low_km},
        "stats": payload.get("stats", {}),
        "summary": {
            "total_alerts": len(scored),
            "high": counts.get("HIGH", 0),
            "medium": counts.get("MEDIUM", 0),
            "low": counts.get("LOW", 0),
            "tightest_km": tightest_km,
            "max_rel_speed_km_s": round(max_rel, 3),
            "earliest_tca_utc": earliest_tca,
        },
        "alerts": scored,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Re-score conjunction JSON offline")
    parser.add_argument("--in-json", type=Path, default=Path("outputs/demo_24h.json"))
    parser.add_argument("--out-json", type=Path, default=Path("outputs/scored_24h.json"))
    parser.add_argument("--high-km", type=float, default=50.0)
    parser.add_argument("--medium-km", type=float, default=250.0)
    parser.add_argument("--low-km", type=float, default=1000.0)
    args = parser.parse_args()

    raw = json.loads(args.in_json.read_text(encoding="utf-8"))
    result = score_alerts(raw, args.high_km, args.medium_km, args.low_km)
    args.out_json.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(f"Summary: {result['summary']}")
    print(f"Saved -> {args.out_json}")


if __name__ == "__main__":
    main()