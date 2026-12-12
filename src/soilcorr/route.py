"""Soil ratings along a pipeline route.

The route is sampled at regular stations. The soil map unit at each station is
looked up, consecutive stations in the same map unit are joined into linear
events, and each event is given the map unit's corrosion rating.
"""

from __future__ import annotations

import csv
import math
from typing import Dict, List, Optional, Sequence, Tuple

from .mapunit import NOT_MAPPED, NOT_RATED, MapUnitSummary, build_components, summarize_map_unit
from .sda import components_sql, horizons_sql, mukeys_at_points_sql

EARTH_RADIUS_M = 6371008.8

Station = Tuple[float, float, float]            # distance along route (m), longitude, latitude
Event = Tuple[str, float, float, str]           # route id, from (m), to (m), value


def haversine_m(lon1: float, lat1: float, lon2: float, lat2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lon2 - lon1) / 2) ** 2
    return 2 * EARTH_RADIUS_M * math.asin(math.sqrt(a))


def densify(coords: Sequence[Tuple[float, float]], step_m: float) -> List[Station]:
    """Stations every step_m along a WGS84 polyline, plus its end point.

    Distances are great-circle distances on a sphere, good to a few tenths of
    a percent. Use the operator's own stationing where exact measures matter.
    """
    if len(coords) < 2 or step_m <= 0:
        raise ValueError("need at least two coordinates and a positive step")
    legs = [haversine_m(*a, *b) for a, b in zip(coords, coords[1:])]
    if any(leg == 0 for leg in legs):
        raise ValueError("route has repeated coordinates")
    total = sum(legs)
    targets = [k * step_m for k in range(int(total // step_m) + 1)]
    if total - targets[-1] > 1e-6:
        targets.append(total)
    stations: List[Station] = []
    leg, leg_start = 0, 0.0
    for m in targets:
        while leg < len(legs) - 1 and m > leg_start + legs[leg]:
            leg_start += legs[leg]
            leg += 1
        f = min(1.0, (m - leg_start) / legs[leg])
        (lon1, lat1), (lon2, lat2) = coords[leg], coords[leg + 1]
        stations.append((m, lon1 + f * (lon2 - lon1), lat1 + f * (lat2 - lat1)))
    return stations


def station_mukeys(client, stations: Sequence[Station], batch: int = 25) -> List[Optional[str]]:
    """The soil map unit key at each station, or None where nothing is mapped."""
    found: List[Optional[str]] = [None] * len(stations)
    for start in range(0, len(stations), batch):
        chunk = stations[start : start + batch]
        rows = client.query(mukeys_at_points_sql([(lon, lat) for _, lon, lat in chunk]))
        for row in rows:
            index = start + int(row["pt"])
            if found[index] is None:          # a point on a boundary can return two units
                found[index] = str(row["mukey"])
    return found


def join_stations(route_id: str, stations: Sequence[Station], values: Sequence[Optional[str]]) -> List[Event]:
    """Join consecutive stations with the same value into linear events.

    Event boundaries fall midway between stations. None becomes NOT_MAPPED.
    """
    if len(stations) != len(values) or len(stations) < 2:
        raise ValueError("need one value per station and at least two stations")
    m = [s[0] for s in stations]
    edges = [m[0]] + [(a + b) / 2 for a, b in zip(m, m[1:])] + [m[-1]]
    labels = [NOT_MAPPED if v is None else v for v in values]
    events: List[Event] = []
    start = 0
    for k in range(1, len(labels) + 1):
        if k == len(labels) or labels[k] != labels[start]:
            if edges[k] > edges[start]:
                events.append((route_id, edges[start], edges[k], labels[start]))
            start = k
    return events


def fetch_summaries(
    client,
    mukeys: Sequence[str],
    field_name: str = "corsteel",
    depth_range_cm: Tuple[float, float] = (50.0, 150.0),
    worst_min_percent: float = 10.0,
    batch: int = 200,
) -> Dict[str, MapUnitSummary]:
    """Query and summarise the given map units."""
    keys = sorted(set(mukeys))
    summaries: Dict[str, MapUnitSummary] = {}
    for start in range(0, len(keys), batch):
        chunk = keys[start : start + batch]
        units, names = build_components(
            client.query(components_sql(chunk)),
            client.query(horizons_sql(chunk, depth_range_cm[1])),
            depth_range_cm,
        )
        for mukey, components in units.items():
            summaries[mukey] = summarize_map_unit(mukey, components, names.get(mukey), field_name, worst_min_percent)
    return summaries


def route_soil_events(
    client,
    route_id: str,
    coords: Sequence[Tuple[float, float]],
    step_m: float = 30.0,
    field_name: str = "corsteel",
    depth_range_cm: Tuple[float, float] = (50.0, 150.0),
    worst_min_percent: float = 10.0,
) -> Tuple[List[Event], Dict[str, MapUnitSummary]]:
    """Map-unit events along a route and a summary of each map unit crossed.

    coords are (longitude, latitude) pairs in WGS84. SSURGO is mapped at
    scales of about 1:12,000 to 1:24,000, so a step much below 30 m adds
    queries without adding information.
    """
    stations = densify(coords, step_m)
    mukeys = station_mukeys(client, stations)
    events = join_stations(route_id, stations, mukeys)
    present = [k for k in mukeys if k is not None]
    summaries = fetch_summaries(client, present, field_name, depth_range_cm, worst_min_percent) if present else {}
    return events, summaries


def rating_events(events: Sequence[Event], summaries: Dict[str, MapUnitSummary], use: str = "dominant") -> List[Event]:
    """Replace map unit keys with ratings and join equal neighbours.

    use is "dominant" or "worst" (see soilcorr.mapunit).
    """
    if use not in ("dominant", "worst"):
        raise ValueError("use must be 'dominant' or 'worst'")
    out: List[Event] = []
    for route_id, a, b, mukey in events:
        if mukey == NOT_MAPPED:
            value = NOT_MAPPED
        elif mukey in summaries:
            value = getattr(summaries[mukey], use)
        else:
            value = NOT_RATED
        if out and out[-1][3] == value and out[-1][0] == route_id and abs(out[-1][2] - a) < 1e-6:
            out[-1] = (route_id, out[-1][1], b, value)
        else:
            out.append((route_id, a, b, value))
    return out


def write_events_csv(path, events: Sequence[Event], value_field: str = "value") -> None:
    with open(path, "w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["route_id", "from_m", "to_m", value_field])
        for route_id, a, b, value in events:
            writer.writerow([route_id, f"{a:.1f}", f"{b:.1f}", value])


def write_summaries_csv(path, summaries: Dict[str, MapUnitSummary]) -> None:
    with open(path, "w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["mukey", "muname", "rating_field", "dominant", "worst", "pct_low", "pct_moderate",
                         "pct_high", "pct_rated", "ph", "ec_ds_m", "drainage"])
        for mukey in sorted(summaries):
            s = summaries[mukey]
            writer.writerow([
                s.mukey, s.name or "", s.field_name, s.dominant, s.worst,
                f"{s.shares.get('Low', 0):g}", f"{s.shares.get('Moderate', 0):g}", f"{s.shares.get('High', 0):g}",
                f"{s.rated_percent:g}",
                "" if s.ph is None else f"{s.ph:.2f}",
                "" if s.ec_ds_m is None else f"{s.ec_ds_m:.2f}",
                s.drainage or "",
            ])
