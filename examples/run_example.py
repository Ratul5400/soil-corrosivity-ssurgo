"""Soil corrosion ratings along a line.

    python examples/run_example.py          constructed data, no network
    python examples/run_example.py --live   query USDA Soil Data Access

The line is an arbitrary one. It is not a pipeline.
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import soilcorr as sc  # noqa: E402
from soilcorr import sample  # noqa: E402


def main() -> None:
    live = "--live" in sys.argv
    client = sc.SDAClient() if live else sample.OfflineClient()
    step = 100.0 if live else 50.0
    print("Source: USDA NRCS Soil Data Access (live query)" if live else "Source: constructed test data (not soil survey data)")

    events, summaries = sc.route_soil_events(client, "LINE-1", sample.EXAMPLE_ROUTE, step_m=step, depth_range_cm=(50, 150))
    total = events[-1][2] - events[0][1]
    print(f"Line length {total:,.0f} m, sampled every {step:g} m, {len(summaries)} map unit(s) crossed\n")

    print("Map units (risk of corrosion to uncoated steel, share of map unit in percent)")
    print(f"  {'mukey':<8} {'dominant':<10} {'worst':<10} {'Low':>4} {'Mod':>4} {'High':>4}  {'pH':>5}  name")
    for mukey in sorted(summaries):
        s = summaries[mukey]
        ph = "  n/a" if s.ph is None else f"{s.ph:5.2f}"
        print(f"  {mukey:<8} {s.dominant:<10} {s.worst:<10} {s.shares.get('Low', 0):>4g} "
              f"{s.shares.get('Moderate', 0):>4g} {s.shares.get('High', 0):>4g}  {ph}  {(s.name or '')[:48]}")

    for use in ("dominant", "worst"):
        rated = sc.rating_events(events, summaries, use)
        print(f"\nRating along the line ({use})")
        for _, a, b, value in rated:
            print(f"  {a:8.0f} to {b:8.0f} m  {value}")
        lengths = {}
        for _, a, b, value in rated:
            lengths[value] = lengths.get(value, 0.0) + (b - a)
        print("  share of length: " + ", ".join(f"{v} {x / total:.1%}" for v, x in sorted(lengths.items(), key=lambda p: -p[1])))

    if not live:
        sc.write_events_csv(ROOT / "data" / "constructed_rating_events.csv", sc.rating_events(events, summaries), "corsteel_dominant")
        sc.write_summaries_csv(ROOT / "data" / "constructed_map_units.csv", summaries)
        print("\nWrote data/constructed_rating_events.csv and data/constructed_map_units.csv")

    print("\n10-point evaluation of one field sample (iron pipe only; example readings)")
    result = sc.ten_point(resistivity_ohm_cm=1900, ph=7.1, redox_mv=40, sulfides="trace", moisture="fair")
    print("  " + ", ".join(f"{k} {v:g}" for k, v in result.points.items()))
    print(f"  total {result.total:g} -> {'corrosive to iron pipe' if result.corrosive else 'below the 10-point threshold'}")


if __name__ == "__main__":
    main()
