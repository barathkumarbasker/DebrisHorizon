from __future__ import annotations

import argparse
import json
import math
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Iterable

from sgp4.api import Satrec, WGS72, jday


@dataclass
class TleObject:
    name: str
    line1: str
    line2: str
    satrec: Satrec
    norad_id: int


@dataclass
class ConjunctionAlert:
    asset_name: str
    asset_norad_id: int
    debris_name: str
    debris_norad_id: int
    tca_utc: str
    min_dist_km: float
    rel_speed_km_s: float
    risk_tier: str  # "HIGH", "MEDIUM", "LOW"


def parse_tle_file(path: Path) -> tuple[list[TleObject], list[str]]:
    """Parse 3-line TLE blocks into Satrec objects, skipping malformed entries."""
    warnings: list[str] = []
    if not path.exists():
        raise FileNotFoundError(f"Missing TLE snapshot: {path}")

    raw_lines = [line.strip() for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    objects: list[TleObject] = []

    i = 0
    while i + 2 < len(raw_lines):
        name, line1, line2 = raw_lines[i], raw_lines[i + 1], raw_lines[i + 2]

        # Handle occasional 2-line entries gracefully if present
        if name.startswith("1 ") and line1.startswith("2 "):
            line2 = line1
            line1 = name
            name = f"SAT-{line1[2:7].strip()}"
            i += 2
        else:
            i += 3

        if not (line1.startswith("1 ") and line2.startswith("2 ")):
            warnings.append(f"Skipped malformed block near '{name}'")
            continue

        try:
            satrec = Satrec.twoline2rv(line1, line2, WGS72)
            norad_id = int(line1[2:7].strip())
        except Exception as exc:
            warnings.append(f"Failed to parse '{name}': {exc}")
            continue

        objects.append(
            TleObject(
                name=name,
                line1=line1,
                line2=line2,
                satrec=satrec,
                norad_id=norad_id,
            )
        )

    return objects, warnings


def build_time_grid(
    start_utc: datetime,
    hours: float = 24.0,
    step_minutes: int = 10,
) -> list[tuple[datetime, float, float]]:
    """Generate (utc_dt, jd, fr) tuples. 24h / 10m + 1 = 145 timestamps."""
    total_steps = int(round((hours * 60.0) / step_minutes))
    grid: list[tuple[datetime, float, float]] = []

    for step in range(total_steps + 1):
        dt = start_utc + timedelta(minutes=step * step_minutes)
        jd, fr = jday(
            dt.year,
            dt.month,
            dt.day,
            dt.hour,
            dt.minute,
            dt.second + dt.microsecond / 1e6,
        )
        grid.append((dt, jd, fr))

    return grid


def propagate_object(
    obj: TleObject,
    time_grid: list[tuple[datetime, float, float]],
) -> tuple[list[tuple[float, float, float] | None], list[tuple[float, float, float] | None], int]:
    """Propagate one Satrec across the grid. Returns (positions_km, velocities_km_s, err_count)."""
    positions: list[tuple[float, float, float] | None] = []
    velocities: list[tuple[float, float, float] | None] = []
    err_count = 0

    for _, jd, fr in time_grid:
        err, r_teme, v_teme = obj.satrec.sgp4(jd, fr)
        if err != 0:
            err_count += 1
            positions.append(None)
            velocities.append(None)
        else:
            positions.append((r_teme[0], r_teme[1], r_teme[2]))
            velocities.append((v_teme[0], v_teme[1], v_teme[2]))

    return positions, velocities, err_count


def classify_risk(
    min_dist_km: float,
    high_km: float,
    medium_km: float,
    low_km: float,
) -> str | None:
    if min_dist_km < high_km:
        return "HIGH"
    if min_dist_km < medium_km:
        return "MEDIUM"
    if min_dist_km <= low_km:
        return "LOW"
    return None


def compute_conjunctions(
    assets: Iterable[TleObject],
    debris_list: Iterable[TleObject],
    time_grid: list[tuple[datetime, float, float]],
    high_km: float = 10.0,
    medium_km: float = 50.0,
    low_km: float = 100.0,
) -> tuple[list[ConjunctionAlert], dict[str, int]]:
    grid_len = len(time_grid)
    asset_list = list(assets)
    debris_items = list(debris_list)

    stats = {
        "assets_loaded": len(asset_list),
        "debris_loaded": len(debris_items),
        "assets_skipped_all_err": 0,
        "debris_skipped_all_err": 0,
        "sgp4_step_errors": 0,
        "pairs_evaluated": 0,
    }

    propagated_assets: list[tuple[TleObject, list, list]] = []
    for asset in asset_list:
        pos, vel, errs = propagate_object(asset, time_grid)
        stats["sgp4_step_errors"] += errs
        if all(p is None for p in pos):
            stats["assets_skipped_all_err"] += 1
            continue
        propagated_assets.append((asset, pos, vel))

    propagated_debris: list[tuple[TleObject, list, list]] = []
    for deb in debris_items:
        pos, vel, errs = propagate_object(deb, time_grid)
        stats["sgp4_step_errors"] += errs
        if all(p is None for p in pos):
            stats["debris_skipped_all_err"] += 1
            continue
        propagated_debris.append((deb, pos, vel))

    alerts: list[ConjunctionAlert] = []

    for asset, a_pos, a_vel in propagated_assets:
        for deb, d_pos, d_vel in propagated_debris:
            best_dist = math.inf
            best_idx = -1
            pairs_checked = False

            for idx in range(grid_len):
                ap = a_pos[idx]
                dp = d_pos[idx]
                if ap is None or dp is None:
                    continue
                pairs_checked = True
                dx = ap[0] - dp[0]
                dy = ap[1] - dp[1]
                dz = ap[2] - dp[2]
                dist = math.sqrt(dx * dx + dy * dy + dz * dz)
                if dist < best_dist:
                    best_dist = dist
                    best_idx = idx

            if not pairs_checked or best_idx < 0:
                continue

            stats["pairs_evaluated"] += 1
            tier = classify_risk(best_dist, high_km, medium_km, low_km)
            if tier is None:
                continue

            av = a_vel[best_idx]
            dv = d_vel[best_idx]
            if av is not None and dv is not None:
                dvx = av[0] - dv[0]
                dvy = av[1] - dv[1]
                dvz = av[2] - dv[2]
                rel_speed = math.sqrt(dvx * dvx + dvy * dvy + dvz * dvz)
            else:
                rel_speed = float("nan")

            tca_dt = time_grid[best_idx][0]
            alerts.append(
                ConjunctionAlert(
                    asset_name=asset.name,
                    asset_norad_id=asset.norad_id,
                    debris_name=deb.name,
                    debris_norad_id=deb.norad_id,
                    tca_utc=tca_dt.isoformat(),
                    min_dist_km=round(best_dist, 3),
                    rel_speed_km_s=round(rel_speed, 3) if not math.isnan(rel_speed) else -1.0,
                    risk_tier=tier,
                )
            )

    tier_rank = {"HIGH": 0, "MEDIUM": 1, "LOW": 2}
    alerts.sort(key=lambda a: (tier_rank.get(a.risk_tier, 9), a.min_dist_km))
    return alerts, stats


def parse_start_utc(value: str | None) -> datetime:
    if not value:
        return datetime.now(timezone.utc)
    dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def main() -> None:
    parser = argparse.ArgumentParser(description="SGP4 orbital conjunction screener")
    parser.add_argument("--assets", type=Path, default=Path("data/assets_tle.txt"))
    parser.add_argument("--debris", type=Path, default=Path("data/debris_tle.txt"))
    parser.add_argument("--hours", type=float, default=24.0)
    parser.add_argument("--step-minutes", type=int, default=10)
    parser.add_argument("--start-utc", type=str, default=None, help="ISO timestamp, e.g. 2026-12-26T00:00:00Z")
    parser.add_argument("--high-km", type=float, default=10.0)
    parser.add_argument("--medium-km", type=float, default=50.0)
    parser.add_argument("--low-km", type=float, default=100.0)
    parser.add_argument("--top", type=int, default=15)
    parser.add_argument("--out-json", type=Path, default=None)
    args = parser.parse_args()

    if not (args.high_km < args.medium_km <= args.low_km):
        parser.error(
            f"Invalid thresholds: require --high-km < --medium-km <= --low-km "
            f"(got high={args.high_km}, medium={args.medium_km}, low={args.low_km})"
        )
    
    assets, asset_warnings = parse_tle_file(args.assets)
    debris, debris_warnings = parse_tle_file(args.debris)

    for w in asset_warnings + debris_warnings:
        print(f"[WARN] {w}")

    start_utc = parse_start_utc(args.start_utc)
    time_grid = build_time_grid(start_utc, hours=args.hours, step_minutes=args.step_minutes)

    alerts, stats = compute_conjunctions(
        assets=assets,
        debris_list=debris,
        time_grid=time_grid,
        high_km=args.high_km,
        medium_km=args.medium_km,
        low_km=args.low_km,
    )

    print(
        f"Window: {time_grid[0][0].isoformat()} -> {time_grid[-1][0].isoformat()} "
        f"({len(time_grid)} steps) | Pairs evaluated: {stats['pairs_evaluated']} | "
        f"Step errors skipped: {stats['sgp4_step_errors']}"
    )
    print(f"Alerts within {args.low_km} km: {len(alerts)}")
    print("-" * 96)
    print(f"{'TIER':<6} {'MIN_KM':>9} {'REL_KM/S':>9} {'TCA (UTC)':<25} {'ASSET':<18} {'DEBRIS'}")
    print("-" * 96)

    for alert in alerts[: args.top]:
        rel_str = f"{alert.rel_speed_km_s:.3f}" if alert.rel_speed_km_s >= 0 else "N/A"
        print(
            f"{alert.risk_tier:<6} {alert.min_dist_km:>9.3f} {rel_str:>9} "
            f"{alert.tca_utc:<25} {alert.asset_name[:17]:<18} {alert.debris_name}"
        )

    if args.out_json:
        args.out_json.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "generated_at_utc": datetime.now(timezone.utc).isoformat(),
            "thresholds_km": {"high": args.high_km, "medium": args.medium_km, "low": args.low_km},
            "stats": stats,
            "alerts": [asdict(a) for a in alerts],
        }
        args.out_json.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        print(f"\nSaved {len(alerts)} alerts to {args.out_json}")


if __name__ == "__main__":
    main()
