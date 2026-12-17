# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Purpose

Builds and compares building footprint datasets for the Pacific Island countries and territories covered by Digital Earth Pacific (DEP). Sources are OpenStreetMap, Overture Maps, VIDA (combined Google/Microsoft/OSM buildings on Source Cooperative), and SPC PCRAFI 2024 building data.

## Environment

- Python is managed with `uv` (`uv sync`, `uv run python ...`). Dependencies: `duckdb` (the extract), `geopandas`, and `apache-sedona[db]` (only used by the unfinished VIDA script).
- `vida.sql` is a DuckDB script (`spatial` and `httpfs` extensions).
- There are no tests or lint configuration.

## Running

All scripts use paths relative to the repository root (e.g. `data/...`), so run them from there:

- `uv run python dep_buildings/overture_buildings.py` — building extract for the newest Overture release (`--release`, `--output-folder`, `--output-bucket`; it uploads only when `--output-bucket` is given). Needs `tippecanoe` on PATH.
- `docker build -t dep-buildings .` — the image Argo runs (tippecanoe + uv environment + preinstalled DuckDB extensions). `.dockerignore` allow-lists only `pyproject.toml`, `uv.lock` and `dep_buildings/`, because the working tree holds tens of GB of data.
- `uv run python dep_buildings/compare_datasets.py` — writes `data/comparison.csv`.

## Pipeline

1. **Extract** (`overture_buildings.py`): Overture Maps is the only source (in the DEP countries it is ~99.96% OpenStreetMap, so the OSM pipeline was dropped). Outputs, fields and Argo usage are in `README.md`. What the README doesn't cover:
   - "latest" comes from the `latest` field of Overture's STAC catalog (`stac.overturemaps.org/catalog.json`).
   - DuckDB queries one EEZ polygon at a time so the `bbox` filter skips Parquet row groups outside it; a single spatial join would lose that. A building belongs to the polygon containing its bbox centre, so it is counted once (the old division-area join duplicated buildings ~4.7×).
   - Build file names with f-strings, not `Path.with_suffix`, because releases end in `.0`.
   - The Argo workflow uses the `public-bucket-writer` service account and is not in `dep-flux`. It is unconfirmed that this account can write to `dep-public-prod`; in `dep-flux` it only writes to `dep-public-staging`.
   - **Running the workflow or passing `--output-bucket` publishes data.** The previously published OSM files (`s3://dep-public-staging/dep_osm_buildings/dep_buildings_0-1-1.*`) were made by the removed `process.sh` and are what coastlines-stats downloads.
2. **VIDA** (`vida_buildings.py`, `vida.sql`): unfinished. VIDA partitions by 3-letter `country_iso` from geoBoundaries, which uses the governing country's code for some territories.
3. **Comparison** (`compare_datasets.py`): counts buildings per country (`ISO_Ter1`) for OSM, Overture (deduplicated by `id`, then spatially joined to the EEZ) and the SPC PCRAFI zip files in `data/`, and writes `data/comparison.csv`.

Country codes are 3-letter `ISO_Ter1` in the EEZ layer, the extract, VIDA and the comparison output; the `vida.sql` division filter uses 2-letter codes.

## Data

Large inputs and outputs (`*.gpkg`, `*.parquet`, `data/`, `maps/comparison.qgz` QGIS project) live untracked in the working tree. Don't commit them.
