# soil-corrosivity-ssurgo

Soil corrosivity along a pipeline route from the public USDA NRCS soil survey
(SSURGO): the corrosion rating of every soil map unit the route crosses,
reported by distance along the line.

> **Status: initial scaffold, version 0.1.0.** The bundled example uses
> constructed data. See "What is not here" before relying on any output.

## What it does

External corrosion is a threat that gas operators must evaluate under both
integrity rules (49 CFR 192.1007(b) for distribution, 192.917(a)(1) for
transmission). Soil is one of its drivers. The NRCS soil survey rates every
mapped soil in the United States for its risk of corrosion to uncoated steel
and to concrete, and publishes the data through the Soil Data Access web
service. This package brings those ratings onto a route.

| Module | What it provides |
|---|---|
| `soilcorr.sda` | A small client for Soil Data Access and the three queries the package needs |
| `soilcorr.mapunit` | Reduction of a map unit's components to a *dominant* and a *worst* rating, with the percentage shares kept; depth-weighted pH and electrical conductivity for a chosen burial depth |
| `soilcorr.route` | Sampling of a route, lookup of the map unit at each station, linear events (route, from, to, rating), CSV output |
| `soilcorr.tenpoint` | The 10-point soil evaluation for iron pipe (ANSI/AWWA C105/A21.5, Appendix A) for field soil-test records |

Two things are kept visible that are often lost:

1. **A map unit is not one soil.** A unit rated "Low" by its largest component
   can contain 10 or 20 percent of a "High" soil. The summary reports both
   the dominant rating and the worst rating above a stated share.
2. **"Not mapped" and "not rated" are not "Low".** Stretches with no soil map
   unit, and map units with no rating (water, urban land, fill), are labelled
   `NOT_MAPPED` and `NOT_RATED`.

## Quick start

Python 3.9 or later. No third-party packages are required.

```
python examples/run_example.py           # constructed data, no network
python examples/run_example.py --live    # queries USDA Soil Data Access
python -m unittest discover -s tests
```

```python
import soilcorr as sc

route = [(-93.6200, 42.0000), (-93.5900, 42.0050), (-93.5600, 42.0100)]   # longitude, latitude (WGS84)
events, summaries = sc.route_soil_events(sc.SDAClient(), "LINE-1", route, step_m=30.0, depth_range_cm=(50, 150))

sc.write_events_csv("corsteel_events.csv", sc.rating_events(events, summaries, use="worst"), "corsteel_worst")
sc.write_summaries_csv("map_units.csv", summaries)
```

The events file has the columns `route_id, from_m, to_m, corsteel_worst` and
can be overlaid with other layers by a dynamic-segmentation tool.

## Input

A route as (longitude, latitude) pairs in WGS84. Distances along the route
are great-circle distances in metres. For field soil tests, `ten_point` takes
resistivity (ohm-cm), pH, redox potential (mV), a sulfide result and a
moisture condition.

## What is not here

- **No operator data.** The bundled map units in `soilcorr.sample` were made
  up to exercise the code. They are not soil survey data.
- **No corrosion rate and no remaining-life estimate.** The NRCS rating is a
  three-class interpretation for *uncoated* steel. It says nothing about
  coating condition or cathodic protection, which govern corrosion on a
  protected pipeline.
- **No field measurements.** SSURGO does not contain soil resistivity, redox
  potential or sulfide tests. The 10-point evaluation needs field data.
- **No validation against leak or inspection records.** TODO(author):
  describe any comparison you carry out, with the data source.

## Limits

SSURGO is mapped at about 1:12,000 to 1:24,000. It describes the natural soil
of an area, not the backfill around a particular pipe, and it is unreliable in
disturbed urban ground. Use the ratings to rank stretches for attention, not
to characterise a dig site. The 10-point evaluation applies to gray and
ductile cast iron only, and its reliability has been questioned in published
reviews. The point table in `tenpoint.py` is a transcription and must be
checked against the current edition of the standard. Soil Data Access is a
shared public service; keep the sampling step reasonable. The package does
not show that a program complies with 49 CFR Part 192.

## Related repositories

`pipeline-dynamic-segmentation` overlays the events written here with flood
and terrain layers. TODO(author): replace the name with a link once it is
public.

## Sources

- Soil Survey Staff, Natural Resources Conservation Service, United States
  Department of Agriculture. Soil Survey Geographic (SSURGO) Database, served
  by Soil Data Access, https://sdmdataaccess.nrcs.usda.gov/
- American Water Works Association. ANSI/AWWA C105/A21.5, *Polyethylene
  Encasement for Ductile-Iron Pipe Systems*, Appendix A.

Related work by the author, which treats corrosion susceptibility as one of
the threat indicators in a distribution risk index:

- Debnath, R. (2026). A GIS-Based Geospatial Risk Modeling Framework for
  Natural Gas Distribution Pipeline Infrastructure Integrity and Resilience.
  *Journal of Sustainable Development and Policy*, 5(1), 1-33.
  doi:10.63125/6z18x885

## Development note

TODO(author): state how this code was developed and tested, including any
tools or assistance used.

## License

TODO(author): choose a license and add a `LICENSE` file before publishing.
