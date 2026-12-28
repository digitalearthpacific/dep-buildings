# DEP Buildings

Building footprints for the 22 Pacific Island countries and territories covered
by [Digital Earth Pacific](https://digitalearthpacific.org) (DEP), extracted from
[Overture Maps](https://overturemaps.org).

## Outputs

Each run publishes two files for one Overture release to
`s3://dep-public-prod/dep_overture_buildings/`:

| File | Format | Projection | Use |
|---|---|---|---|
| `dep_overture_buildings_<release>.gpkg` | GeoPackage, layer `dep_buildings` | EPSG:3832 | Desktop GIS, analysis with geopandas |
| `dep_overture_buildings_<release>.pmtiles` | PMTiles, layer `buildings`, zoom 0–13 | Web Mercator | Web maps |

`<release>` is the Overture release used, e.g. `2026-12-16.0`.

The GeoPackage is in EPSG:3832 (metres, centred on the Pacific), unlike the
earlier OSM file `dep_buildings_0-1-1.gpkg`, which is in EPSG:4326 (degrees).
Reproject it if your code expects longitude and latitude.

Each building has these fields:

| Field | Description |
|---|---|
| `id` | Overture's stable building ID (GeoPackage only, to keep the tiles small) |
| `ISO_Ter1` | Three-letter code of the country whose exclusive economic zone (EEZ) contains the building |
| `source` | Where the footprint came from, e.g. `OpenStreetMap` or `Microsoft ML Buildings` |
| `subtype`, `class` | Building type, e.g. `residential` / `house` |
| `name` | Building name, if any |
| `height`, `num_floors` | Height in metres and number of floors, if known |

A building belongs to the EEZ that contains the centre of its bounding box.
The EEZ boundaries are DEP's
[`country_boundary_eez.gpkg`](https://dep-public-staging.s3.us-west-2.amazonaws.com/aoi/country_boundary_eez.gpkg)
(layer `EEZ_IncludingLandMasses`).

## Why Overture

In the DEP countries, Overture's buildings are almost entirely OpenStreetMap
(OSM). In release `2026-12-16.0`, 99.96% of the 1,852,210 buildings came from
OSM; the rest are 736 Microsoft and 3 Google footprints, all in Papua New Guinea.
Extracting from Overture gives the same buildings as OSM with stable IDs and a
consistent schema. It is also much less processing: the extract takes about two
minutes and reads only the parts of Overture's files that cover the Pacific,
instead of downloading and converting the whole Australia–Oceania OSM extract.

Overture's copy of OSM is a few weeks older than OSM itself.

The earlier OSM-based files in `s3://dep-public-staging/dep_osm_buildings/`
(version `0-1-1`, September 2025) were made by a script that has since been
removed.

## Running locally

Install [uv](https://docs.astral.sh/uv/) and
[tippecanoe](https://github.com/felt/tippecanoe) (for the PMTiles file), then from
the repository root:

```bash
uv sync
uv run python dep_buildings/overture_buildings.py
```

This uses the newest Overture release that is at least two days old, which skips
a release still being uploaded, and writes the outputs to `data/`. Options:

- `--release 2026-12-16.0`: use a specific release instead of the newest
- `--output-folder <folder>`: write somewhere other than `data/`
- `--output-bucket <bucket>`: also upload to `s3://<bucket>/dep_overture_buildings/`
  (uses your AWS credentials). Nothing is uploaded without this option.

## Tests

```bash
uv run pytest                  # all tests; most read data over the network
uv run pytest -m "not network" # offline tests only
```

The network tests extract Tuvalu from Overture, which takes about a minute. The
PMTiles test is skipped if `tippecanoe` isn't installed. The GitHub Action runs
all tests inside the Docker image before pushing it.

## Running on Argo

The workflow runs on the DEP prod Argo cluster and is started by hand. By
default it uses Overture release `2026-12-16.0` and image tag `v0.2.1`.

```bash
argo submit -n argo .argo/overture-buildings.yaml
argo submit -n argo .argo/overture-buildings.yaml -p release=latest
```

Parameters (see `.argo/overture-buildings.yaml`):

- `image-tag`: tag of `ghcr.io/digitalearthpacific/dep-buildings` (default `v0.2.1`)
- `release`: Overture release (default `2026-12-16.0`; `latest` uses the newest
  release that is at least two days old)
- `bucket`: output bucket (default `dep-public-prod`)

The image is built from the `Dockerfile` and pushed to the GitHub Container
Registry by the GitHub Action in `.github/workflows/build-push-docker.yml` on
every push to `main` and every release. Pull requests only check that the image
builds.

## License

The code is under the license in `LICENSE`. Overture's building data is
published under the [Open Database License (ODbL)](https://opendatacommons.org/licenses/odbl/),
which requires attribution to OpenStreetMap contributors and Overture Maps
Foundation.
