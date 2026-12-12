"""Queries to the USDA NRCS Soil Data Access (SDA) web service.

SDA serves the SSURGO soil survey. Queries are SQL sent by HTTP POST; results
come back as rows of strings. This module builds the three queries the package
needs and nothing else. Coordinates are WGS84 longitude and latitude.

Service documentation: https://sdmdataaccess.nrcs.usda.gov/
"""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from typing import Dict, List, Optional, Sequence, Tuple

SDA_URL = "https://sdmdataaccess.sc.egov.usda.gov/Tabular/post.rest"

Row = Dict[str, Optional[str]]


class SDAError(RuntimeError):
    """Raised when the service cannot be reached or rejects a query."""


class SDAClient:
    """Minimal client for the SDA tabular service.

    pause is a delay in seconds after each request. Keep requests modest: the
    service is public and shared.
    """

    def __init__(self, url: str = SDA_URL, timeout: float = 60.0, user_agent: str = "soilcorr/0.1", pause: float = 0.2):
        self.url = url
        self.timeout = timeout
        self.user_agent = user_agent
        self.pause = pause

    def query(self, sql: str) -> List[Row]:
        body = json.dumps({"format": "JSON+COLUMNNAME", "query": sql}).encode("utf-8")
        request = urllib.request.Request(
            self.url, data=body, headers={"Content-Type": "application/json", "User-Agent": self.user_agent}
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                payload = json.loads(response.read().decode("utf-8"))
        except (urllib.error.URLError, TimeoutError, ValueError) as exc:
            raise SDAError(f"Soil Data Access request failed: {exc}") from exc
        finally:
            if self.pause:
                time.sleep(self.pause)
        return rows_from_payload(payload)


def rows_from_payload(payload: dict) -> List[Row]:
    """Convert a JSON+COLUMNNAME response to a list of dictionaries.

    An empty result arrives as an empty object.
    """
    table = payload.get("Table") if isinstance(payload, dict) else None
    if not table:
        return []
    columns = table[0]
    return [dict(zip(columns, row)) for row in table[1:]]


def _check_mukeys(mukeys: Sequence[str]) -> List[str]:
    keys = sorted({str(k).strip() for k in mukeys})
    if not keys:
        raise ValueError("no map unit keys given")
    for key in keys:
        if not key.isdigit():
            raise ValueError(f"map unit key must be digits only, got {key!r}")
    return keys


def mukeys_at_points_sql(points: Sequence[Tuple[float, float]]) -> str:
    """Query for the map unit at each (longitude, latitude) point.

    The result has the columns pt (position of the point in the input) and
    mukey. A point with no soil map unit returns no row.
    """
    if not points:
        raise ValueError("no points given")
    parts = []
    for index, (lon, lat) in enumerate(points):
        lon, lat = float(lon), float(lat)
        if not (-180.0 <= lon <= 180.0 and -90.0 <= lat <= 90.0):
            raise ValueError(f"point {index} is not a WGS84 longitude and latitude: {lon}, {lat}")
        parts.append(
            f"SELECT {index} AS pt, mukey FROM "
            f"SDA_Get_Mukey_from_intersection_with_WktWgs84('point({lon:.7f} {lat:.7f})')"
        )
    return " UNION ALL ".join(parts)


def components_sql(mukeys: Sequence[str]) -> str:
    """Query for the components of the given map units with their ratings."""
    keys = ",".join(f"'{k}'" for k in _check_mukeys(mukeys))
    return (
        "SELECT m.mukey, m.muname, c.cokey, c.compname, c.comppct_r, c.majcompflag, "
        "c.corsteel, c.corcon, c.drainagecl "
        "FROM mapunit m LEFT JOIN component c ON c.mukey = m.mukey "
        f"WHERE m.mukey IN ({keys}) ORDER BY m.mukey, c.comppct_r DESC"
    )


def horizons_sql(mukeys: Sequence[str], bottom_cm: float) -> str:
    """Query for horizon pH and electrical conductivity down to bottom_cm."""
    keys = ",".join(f"'{k}'" for k in _check_mukeys(mukeys))
    return (
        "SELECT c.mukey, c.cokey, h.hzdept_r, h.hzdepb_r, h.ph1to1h2o_r, h.ec_r "
        "FROM component c INNER JOIN chorizon h ON h.cokey = c.cokey "
        f"WHERE c.mukey IN ({keys}) AND h.hzdept_r < {float(bottom_cm):.1f} "
        "ORDER BY c.mukey, c.cokey, h.hzdept_r"
    )
