"""The 10-point soil evaluation for iron pipe.

The procedure is published in Appendix A of ANSI/AWWA C105/A21.5 and was
developed by the Cast Iron Pipe Research Association (now DIPRA). Five field
measurements are scored and the points added. A total of 10 or more indicates
soil that is corrosive to gray and ductile cast-iron pipe.

It applies to iron pipe only. It is not a method for steel pipe, and it is a
screening test: published reviews of failure records have questioned its
reliability, so it should not be the only evidence for a decision.

THE POINT VALUES BELOW MUST BE CHECKED AGAINST THE CURRENT EDITION OF THE
STANDARD BEFORE USE. The resistivity bands are those of the 2018 edition;
earlier editions used lower bands (starting at 700 ohm-cm). The standard
itself is the authority; this table is a transcription.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, Optional

CORROSIVE_AT = 10.0

SULFIDE_POINTS = {"positive": 3.5, "trace": 2.0, "negative": 0.0}
MOISTURE_POINTS = {
    "poor": 2.0,   # poor drainage, continuously wet
    "fair": 1.0,   # fair drainage, generally moist
    "good": 0.0,   # good drainage, generally dry
}

# NRCS drainage classes mapped to the three moisture conditions. This mapping
# is an assumption of this package, not part of the standard.
DRAINAGE_TO_MOISTURE = {
    "very poorly drained": "poor",
    "poorly drained": "poor",
    "somewhat poorly drained": "fair",
    "moderately well drained": "fair",
    "well drained": "good",
    "somewhat excessively drained": "good",
    "excessively drained": "good",
}


@dataclass
class TenPointResult:
    points: Dict[str, float]

    @property
    def total(self) -> float:
        return sum(self.points.values())

    @property
    def corrosive(self) -> bool:
        return self.total >= CORROSIVE_AT


def resistivity_points(ohm_cm: float) -> float:
    if ohm_cm <= 0:
        raise ValueError("resistivity must be positive")
    if ohm_cm < 1500:
        return 10.0
    if ohm_cm <= 1800:
        return 8.0
    if ohm_cm <= 2100:
        return 5.0
    if ohm_cm <= 2500:
        return 2.0
    if ohm_cm <= 3000:
        return 1.0
    return 0.0


def redox_points(millivolts: float) -> float:
    if millivolts > 100:
        return 0.0
    if millivolts >= 50:
        return 3.5
    if millivolts >= 0:
        return 4.0
    return 5.0


def ph_points(ph: float, sulfides: str, redox_mv: float) -> float:
    if not 0 <= ph <= 14:
        raise ValueError("pH must be between 0 and 14")
    if ph <= 2:
        return 5.0
    if ph <= 4:
        return 3.0
    if ph > 8.5:
        return 3.0
    # Neutral soil scores 3 only where sulfides are present with low or negative redox.
    if 6.5 <= ph <= 7.5 and sulfides in ("positive", "trace") and redox_mv <= 100:
        return 3.0
    return 0.0


def ten_point(resistivity_ohm_cm: float, ph: float, redox_mv: float, sulfides: str, moisture: str) -> TenPointResult:
    """Score one soil sample.

    sulfides is "positive", "trace" or "negative"; moisture is "poor", "fair"
    or "good" (drainage condition at the sample).
    """
    sulfides, moisture = sulfides.strip().lower(), moisture.strip().lower()
    if sulfides not in SULFIDE_POINTS:
        raise ValueError(f"sulfides must be one of {sorted(SULFIDE_POINTS)}")
    if moisture not in MOISTURE_POINTS:
        raise ValueError(f"moisture must be one of {sorted(MOISTURE_POINTS)}")
    return TenPointResult(
        {
            "resistivity": resistivity_points(resistivity_ohm_cm),
            "ph": ph_points(ph, sulfides, redox_mv),
            "redox": redox_points(redox_mv),
            "sulfides": SULFIDE_POINTS[sulfides],
            "moisture": MOISTURE_POINTS[moisture],
        }
    )


def moisture_from_drainage(drainage_class: Optional[str]) -> Optional[str]:
    """Moisture condition implied by an NRCS drainage class, or None."""
    if not drainage_class:
        return None
    return DRAINAGE_TO_MOISTURE.get(drainage_class.strip().lower())
