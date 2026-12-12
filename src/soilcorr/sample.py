"""Constructed soil data for examples and tests, and an offline client.

The map units, components and values below were made up to exercise the code.
They are in the format the Soil Data Access service returns, but they are not
soil survey data and describe no real place.
"""

from __future__ import annotations

import re
from typing import Dict, List, Optional

# An arbitrary straight line used by the example. It is not a pipeline.
EXAMPLE_ROUTE = [(-93.6200, 42.0000), (-93.5900, 42.0050), (-93.5600, 42.0100)]

_COMPONENTS = {
    "900001": ("Constructed unit A", [
        ("1", "Alpha", "70", "Yes", "Low", "Low", "Well drained"),
        ("2", "Beta", "20", "Yes", "Moderate", "Low", "Moderately well drained"),
        ("3", "Gamma", "10", "No ", "High", "Moderate", "Poorly drained"),
    ]),
    "900002": ("Constructed unit B", [
        ("4", "Delta", "55", "Yes", "High", "Moderate", "Poorly drained"),
        ("5", "Epsilon", "45", "Yes", "Moderate", "Low", "Somewhat poorly drained"),
    ]),
    "900003": ("Constructed unit C (water)", [
        ("6", "Water", "100", "Yes", None, None, None),
    ]),
}

# cokey -> (top cm, bottom cm, pH, EC dS/m)
_HORIZONS = {
    "1": [("0", "30", "6.2", "0"), ("30", "152", "6.8", "0.2")],
    "2": [("0", "99", "6.5", "0"), ("99", "152", "6.7", "0")],
    "3": [("0", "152", "7.4", "1.5")],
    "4": [("0", "40", "7.6", "2"), ("40", "152", "8.0", "4")],
    "5": [("0", "152", "7.2", None)],
}


def _mukey_for_longitude(lon: float) -> Optional[str]:
    if lon < -93.605:
        return "900001"
    if lon < -93.585:
        return "900002"
    if lon < -93.580:
        return None          # an unmapped strip
    if lon < -93.572:
        return "900003"
    return "900001"


class OfflineClient:
    """Answers the package's three queries from the constructed data above."""

    def __init__(self) -> None:
        self.queries: List[str] = []

    def query(self, sql: str) -> List[Dict[str, Optional[str]]]:
        self.queries.append(sql)
        if "SDA_Get_Mukey_from_intersection_with_WktWgs84" in sql:
            rows = []
            for pt, lon, _lat in re.findall(r"SELECT (\d+) AS pt.*?point\((-?[\d.]+) (-?[\d.]+)\)", sql):
                mukey = _mukey_for_longitude(float(lon))
                if mukey:
                    rows.append({"pt": pt, "mukey": mukey})
            return rows
        keys = [k for k in re.findall(r"'(\d+)'", sql) if k in _COMPONENTS]
        if "chorizon" in sql:
            return [
                {"mukey": k, "cokey": c[0], "hzdept_r": h[0], "hzdepb_r": h[1], "ph1to1h2o_r": h[2], "ec_r": h[3]}
                for k in keys for c in _COMPONENTS[k][1] for h in _HORIZONS.get(c[0], [])
            ]
        return [
            {"mukey": k, "muname": _COMPONENTS[k][0], "cokey": c[0], "compname": c[1], "comppct_r": c[2],
             "majcompflag": c[3], "corsteel": c[4], "corcon": c[5], "drainagecl": c[6]}
            for k in keys for c in _COMPONENTS[k][1]
        ]
