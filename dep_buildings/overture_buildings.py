"""Extract Overture Maps buildings for the Digital Earth Pacific (DEP) countries.

Reads the Overture building data straight from its public S3 bucket and keeps
buildings whose bounding-box centre falls inside a DEP country's exclusive
economic zone (EEZ). Each building gets that country's ISO_Ter1 code.

Writes a GeoPackage and a PMTiles file, and uploads them to an S3 bucket if one
is given.

Run from the repository root:
    uv run python dep_buildings/overture_buildings.py [--release 2026-12-16.0] [--output-bucket dep-public-prod]
"""

import argparse
import re
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path

import boto3
import duckdb
import geopandas as gpd
from botocore import UNSIGNED
from botocore.config import Config

OUTPUT_PREFIX = "dep_overture_buildings"
RELEASE_PATTERN = re.compile(r"\d{4}-\d{2}-\d{2}\.\d+")


def main() -> None:
    args = parse_args()
    release = newest_settled_release() if args.release == "latest" else args.release
    print(f"Using Overture release {release}")

    connection = connect()
    extract_buildings(connection, release, load_eez_parts())
    outputs = write_outputs(connection, Path(args.output_folder), release)

    if args.output_bucket:
        upload(outputs, args.output_bucket)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--release",
        default="latest",
        type=release_name,
        help="Overture release, e.g. 2026-12-16.0, or 'latest' (default): the "
        "newest release that is at least two days old",
    )
    parser.add_argument(
        "--output-folder", default="data", help="Local folder for the outputs"
    )
    parser.add_argument(
        "--output-bucket",
        help="S3 bucket to upload the outputs to. Nothing is uploaded if omitted.",
    )
    return parser.parse_args()


def release_name(value: str) -> str:
    """Check a --release value. It goes into SQL, so it must look like 2026-12-16.0."""
    if value != "latest" and not RELEASE_PATTERN.fullmatch(value):
        raise argparse.ArgumentTypeError(
            f"'{value}' is not an Overture release like 2026-12-16.0 or 'latest'"
        )
    return value


def newest_settled_release() -> str:
    """Newest Overture release that is at least two days old.

    Reads the release folders in Overture's bucket instead of its STAC catalog,
    which often refuses requests (HTTP 429). Overture uploads a release on its
    release day, so skipping the last two days avoids a partly uploaded one.
    """
    s3 = boto3.client(
        "s3", region_name="us-west-2", config=Config(signature_version=UNSIGNED)
    )
    folders = s3.list_objects_v2(
        Bucket="overturemaps-us-west-2", Prefix="release/", Delimiter="/"
    ).get("CommonPrefixes", [])
    releases = [folder["Prefix"].split("/")[1] for folder in folders]

    # Release names start with their date, e.g. 2026-12-16.0
    cutoff = (datetime.now(timezone.utc) - timedelta(days=2)).date().isoformat()
    settled = [
        release
        for release in releases
        if RELEASE_PATTERN.fullmatch(release) and release[:10] <= cutoff
    ]
    if not settled:
        raise RuntimeError(f"No Overture release from {cutoff} or earlier in {releases}")
    return max(settled)


def connect() -> duckdb.DuckDBPyConnection:
    """Open DuckDB with spatial support and anonymous access to Overture's bucket."""
    connection = duckdb.connect()
    connection.sql("INSTALL spatial; LOAD spatial; INSTALL httpfs; LOAD httpfs;")
    connection.sql("CREATE SECRET (TYPE s3, PROVIDER config, REGION 'us-west-2')")
    return connection


def extract_buildings(
    connection: duckdb.DuckDBPyConnection, release: str, eez_parts: gpd.GeoDataFrame
) -> None:
    """Fill a `buildings` table (EPSG:4326) with the buildings in the given EEZ polygons."""
    connection.sql(
        """
        CREATE TABLE buildings (
            id VARCHAR, ISO_Ter1 VARCHAR, source VARCHAR, subtype VARCHAR,
            class VARCHAR, name VARCHAR, height DOUBLE, num_floors INTEGER,
            geometry GEOMETRY
        )
        """
    )
    # Query each EEZ polygon separately so the bounding-box filter lets
    # DuckDB skip the parts of the Overture files outside it
    for eez_part in eez_parts.itertuples():
        added = add_buildings(connection, release, eez_part)
        print(f"{eez_part.ISO_Ter1}: {added:,} buildings")
    total = connection.sql("SELECT count(*) FROM buildings").fetchone()[0]
    print(f"Extracted {total:,} buildings")


def load_eez_parts() -> gpd.GeoDataFrame:
    """DEP EEZ boundaries, one row per polygon. The file is already split at 180°."""
    eez = gpd.read_file(
        "https://dep-public-staging.s3.us-west-2.amazonaws.com/aoi/country_boundary_eez.gpkg",
        layer="EEZ_IncludingLandMasses",
    )
    return eez.loc[:, ["ISO_Ter1", "geometry"]].explode(index_parts=False)


def add_buildings(
    connection: duckdb.DuckDBPyConnection, release: str, eez_part
) -> int:
    """Add the Overture buildings whose bounding-box centre is inside one EEZ polygon.

    Returns the number of buildings added.
    """
    xmin, ymin, xmax, ymax = eez_part.geometry.bounds
    return connection.execute(
        f"""
        INSERT INTO buildings
        SELECT id, $iso, sources[1].dataset, subtype, class, names.primary,
               height, num_floors, geometry
        FROM read_parquet('s3://overturemaps-us-west-2/release/{release}/theme=buildings/type=building/*.parquet')
        WHERE bbox.xmin <= $xmax AND bbox.xmax >= $xmin
          AND bbox.ymin <= $ymax AND bbox.ymax >= $ymin
          AND ST_Contains(
                ST_GeomFromText($eez_wkt),
                ST_Point((bbox.xmin + bbox.xmax) / 2, (bbox.ymin + bbox.ymax) / 2))
        """,
        {
            "iso": eez_part.ISO_Ter1,
            "eez_wkt": eez_part.geometry.wkt,
            "xmin": xmin,
            "ymin": ymin,
            "xmax": xmax,
            "ymax": ymax,
        },
    ).fetchone()[0]


def write_outputs(
    connection: duckdb.DuckDBPyConnection, output_folder: Path, release: str
) -> list[Path]:
    """Write the GeoPackage and PMTiles files. Returns their paths."""
    output_folder.mkdir(parents=True, exist_ok=True)
    # Not Path.with_suffix: it would treat the ".0" in the release as a suffix
    stem = output_folder / f"{OUTPUT_PREFIX}_{release}"
    geopackage, pmtiles = (
        Path(f"{stem}.{extension}") for extension in ("gpkg", "pmtiles")
    )
    write_geopackage(connection, geopackage)
    write_pmtiles(connection, pmtiles)
    print(f"Wrote {geopackage} and {pmtiles}")
    return [geopackage, pmtiles]


def write_geopackage(connection: duckdb.DuckDBPyConnection, output: Path) -> None:
    """GeoPackage in EPSG:3832, the Pacific-centred projection."""
    # GDAL won't overwrite an existing GeoPackage
    output.unlink(missing_ok=True)
    connection.sql(
        f"""
        COPY (
            SELECT * REPLACE (
                ST_Transform(geometry, 'EPSG:4326', 'EPSG:3832', always_xy := true) AS geometry)
            FROM buildings
        ) TO '{output}'
        WITH (FORMAT GDAL, DRIVER 'GPKG', SRS 'EPSG:3832', LAYER_NAME 'dep_buildings')
        """
    )


def write_pmtiles(connection: duckdb.DuckDBPyConnection, output: Path) -> None:
    """Vector tiles (layer `buildings`, zooms 0-13) for web maps."""
    # tippecanoe reads FlatGeobuf in EPSG:4326 directly
    flatgeobuf = output.with_suffix(".fgb")
    flatgeobuf.unlink(missing_ok=True)
    connection.sql(
        f"""
        COPY buildings TO '{flatgeobuf}'
        WITH (FORMAT GDAL, DRIVER 'FlatGeobuf', SRS 'EPSG:4326')
        """
    )
    # By default tippecanoe simplifies tiles over 500 KB, which loses most of the
    # buildings in dense areas, so turn that limit off. Leaving out the long
    # building IDs keeps the tiles small without it
    subprocess.run(
        [
            "tippecanoe", "-z13", "-f", "-l", "buildings", "-x", "id",
            "--no-tile-size-limit",
            "-o", str(output), str(flatgeobuf),
        ],
        check=True,
    )
    flatgeobuf.unlink()


def upload(outputs: list[Path], bucket: str) -> None:
    """Upload the outputs to s3://<bucket>/dep_overture_buildings/."""
    s3 = boto3.client("s3", region_name="us-west-2")
    for output in outputs:
        key = f"{OUTPUT_PREFIX}/{output.name}"
        s3.upload_file(str(output), bucket, key)
        print(f"Uploaded s3://{bucket}/{key}")


if __name__ == "__main__":
    main()
