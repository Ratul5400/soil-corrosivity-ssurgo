"""Summarise the corrosion ratings of a soil map unit.

A SSURGO map unit is made of components (soils), each covering a stated
percentage of the unit and each with its own rating. NRCS rates the risk of
corrosion to uncoated steel (corsteel) and to concrete (corcon) as Low,
Moderate or High. This module reduces the components to one value per map
unit in two documented ways and keeps the shares, so the choice is visible.

    dominant   the rating covering the largest share of the map unit
               ("dominant condition"); a tie goes to the more severe rating
    worst      the most severe rating that covers at least min_percent of
               the map unit

pH and electrical conductivity are averaged over a depth range chosen by the
user (pipe burial depth), weighted by horizon thickness and then by component
percentage. The pH average is arithmetic, as in standard SSURGO aggregation.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

RATING_ORDER = ("Low", "Moderate", "High")
NOT_MAPPED = "NOT_MAPPED"   # no soil map unit at this location
NOT_RATED = "NOT_RATED"     # a map unit exists but no component carries a rating


def _number(value) -> Optional[float]:
    if value is None or str(value).strip() == "":
        return None
    try:
        return float(value)
    except ValueError:
        return None


def _text(value) -> Optional[str]:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


@dataclass
class Component:
    mukey: str
    cokey: str
    name: Optional[str]
    percent: Optional[float]
    major: bool
    corsteel: Optional[str]
    corcon: Optional[str]
    drainage: Optional[str]
    ph: Optional[float] = None
    ec_ds_m: Optional[float] = None


@dataclass
class MapUnitSummary:
    mukey: str
    name: Optional[str]
    field_name: str
    shares: Dict[str, float] = field(default_factory=dict)   # rating -> percent of map unit
    rated_percent: float = 0.0
    dominant: str = NOT_RATED
    worst: str = NOT_RATED
    ph: Optional[float] = None
    ec_ds_m: Optional[float] = None
    drainage: Optional[str] = None                           # of the largest component


def _depth_mean(horizons: Sequence[Tuple[float, float, Optional[float]]], top: float, bottom: float) -> Optional[float]:
    weighted = thickness = 0.0
    for hz_top, hz_bottom, value in horizons:
        if value is None:
            continue
        overlap = min(hz_bottom, bottom) - max(hz_top, top)
        if overlap > 0:
            weighted += value * overlap
            thickness += overlap
    return weighted / thickness if thickness > 0 else None


def build_components(
    component_rows: Iterable[dict],
    horizon_rows: Iterable[dict] = (),
    depth_range_cm: Tuple[float, float] = (50.0, 150.0),
) -> Tuple[Dict[str, List[Component]], Dict[str, Optional[str]]]:
    """Turn SDA rows into components grouped by map unit.

    Returns (components by mukey, map unit name by mukey). A map unit with no
    components appears with an empty list.
    """
    top, bottom = depth_range_cm
    if not bottom > top >= 0:
        raise ValueError("depth range must be (top, bottom) in cm with bottom > top >= 0")
    by_cokey: Dict[str, List[Tuple[float, float, Optional[float], Optional[float]]]] = {}
    for row in horizon_rows:
        hz_top, hz_bottom = _number(row.get("hzdept_r")), _number(row.get("hzdepb_r"))
        if hz_top is None or hz_bottom is None:
            continue
        by_cokey.setdefault(str(row["cokey"]), []).append(
            (hz_top, hz_bottom, _number(row.get("ph1to1h2o_r")), _number(row.get("ec_r")))
        )

    units: Dict[str, List[Component]] = {}
    names: Dict[str, Optional[str]] = {}
    for row in component_rows:
        mukey = str(row["mukey"])
        units.setdefault(mukey, [])
        names[mukey] = _text(row.get("muname"))
        if row.get("cokey") is None:
            continue
        cokey = str(row["cokey"])
        horizons = by_cokey.get(cokey, [])
        units[mukey].append(
            Component(
                mukey=mukey,
                cokey=cokey,
                name=_text(row.get("compname")),
                percent=_number(row.get("comppct_r")),
                major=(_text(row.get("majcompflag")) or "").lower() == "yes",
                corsteel=_text(row.get("corsteel")),
                corcon=_text(row.get("corcon")),
                drainage=_text(row.get("drainagecl")),
                ph=_depth_mean([(a, b, ph) for a, b, ph, _ in horizons], top, bottom),
                ec_ds_m=_depth_mean([(a, b, ec) for a, b, _, ec in horizons], top, bottom),
            )
        )
    return units, names


def summarize_map_unit(
    mukey: str,
    components: Sequence[Component],
    name: Optional[str] = None,
    field_name: str = "corsteel",
    worst_min_percent: float = 10.0,
) -> MapUnitSummary:
    """Reduce a map unit's components to dominant and worst ratings."""
    if field_name not in ("corsteel", "corcon"):
        raise ValueError("field_name must be 'corsteel' or 'corcon'")
    summary = MapUnitSummary(mukey=mukey, name=name, field_name=field_name)
    for c in components:
        rating = getattr(c, field_name)
        if rating is None or c.percent is None:
            continue
        if rating not in RATING_ORDER:
            raise ValueError(f"map unit {mukey}: unexpected rating {rating!r}")
        summary.shares[rating] = summary.shares.get(rating, 0.0) + c.percent
    summary.rated_percent = sum(summary.shares.values())
    if summary.shares:
        severity = {r: i for i, r in enumerate(RATING_ORDER)}
        summary.dominant = max(summary.shares, key=lambda r: (summary.shares[r], severity[r]))
        eligible = [r for r, pct in summary.shares.items() if pct >= worst_min_percent]
        summary.worst = max(eligible, key=lambda r: severity[r]) if eligible else summary.dominant

    def weighted(attribute: str) -> Optional[float]:
        pairs = [(getattr(c, attribute), c.percent) for c in components
                 if getattr(c, attribute) is not None and c.percent]
        total = sum(p for _, p in pairs)
        return sum(v * p for v, p in pairs) / total if total > 0 else None

    summary.ph = weighted("ph")
    summary.ec_ds_m = weighted("ec_ds_m")
    with_percent = [c for c in components if c.percent is not None]
    if with_percent:
        summary.drainage = max(with_percent, key=lambda c: c.percent).drainage
    return summary
