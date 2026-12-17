# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Purpose

Extracts building footprints from Overture Maps for the Pacific Island countries and territories covered by Digital Earth Pacific (DEP).

## Environment

- Python is managed with `uv` (`uv sync`, `uv run python ...`). Dependencies: `duckdb` (the extract), `geopandas` and `boto3` (the upload).
- Tests are in `tests/` (`uv run pytest`). Most read Overture and DEP data over the network; `uv run pytest -m "not network"` skips them, and the PMTiles test is skipped without `tippecanoe`. CI runs them in the Dockerfile's `test` stage before pushing the image. There is no lint configuration.

## Running

The script uses paths relative to the repository root (e.g. `data/...`), so run them from there:

- `uv run python dep_buildings/overture_buildings.py` — building extract for the newest Overture release (`--release`, `--output-folder`, `--output-bucket`; it uploads only when `--output-bucket` is given). Needs `tippecanoe` on PATH.
- `docker build -t dep-buildings .` — the image Argo runs (tippecanoe + uv environment + preinstalled DuckDB extensions). `.dockerignore` allow-lists only `pyproject.toml`, `uv.lock` and `dep_buildings/`, because the working tree holds tens of GB of data.

## Pipeline

**Extract** (`overture_buildings.py`): Overture Maps is the only source (in the DEP countries it is ~99.96% OpenStreetMap, so the OSM pipeline was dropped). Outputs, fields and Argo usage are in `README.md`. What the README doesn't cover:
   - "latest" is the newest release folder in `s3://overturemaps-us-west-2/release/` that is at least two days old. Overture's STAC catalog (`stac.overturemaps.org`) intermittently returns HTTP 429, and Overture uploads a release on its release day, so a lag of two days avoids a partly uploaded release. Overture keeps releases for only 60 days, so don't pin a release in tests.
   - DuckDB queries one EEZ polygon at a time so the `bbox` filter skips Parquet row groups outside it; a single spatial join would lose that. A building belongs to the polygon containing its bbox centre, so it is counted once (the old division-area join duplicated buildings ~4.7×).
   - Build file names with f-strings, not `Path.with_suffix`, because releases end in `.0`.
   - The Argo workflow uses the `public-bucket-writer` service account and is not in `dep-flux`. It is unconfirmed that this account can write to `dep-public-prod`; in `dep-flux` it only writes to `dep-public-staging`.
   - **Running the workflow or passing `--output-bucket` publishes data.** The previously published OSM files (`s3://dep-public-staging/dep_osm_buildings/dep_buildings_0-1-1.*`) were made by the removed `process.sh` and are what coastlines-stats downloads.

Country codes are 3-letter `ISO_Ter1`, from the EEZ layer.

## Data

Large inputs and outputs (`*.gpkg`, `*.parquet`, `data/`, `maps/comparison.qgz` QGIS project) live untracked in the working tree. Don't commit them.
