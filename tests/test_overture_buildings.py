"""Tests for the Overture building extract.

The network tests extract Tuvalu from the newest settled Overture release. Tuvalu is
small, and its EEZ is split into two polygons at 180°. Skip them offline with
`pytest -m "not network"`.
"""

import argparse
import shutil
from datetime import date, timedelta
from pathlib import Path

import geopandas as gpd
import pyogrio
import pytest

import overture_buildings


@pytest.mark.parametrize("value", ["latest", "2026-12-16.0"])
def test_release_name_accepts_valid_values(value):
    assert overture_buildings.release_name(value) == value


@pytest.mark.parametrize("value", ["2026-12-16", "2026-12-16.0'; DROP TABLE x", ""])
def test_release_name_rejects_invalid_values(value):
    with pytest.raises(argparse.ArgumentTypeError):
        overture_buildings.release_name(value)


@pytest.mark.network
def test_newest_settled_release_is_at_least_two_days_old():
    release = overture_buildings.newest_settled_release()
    assert overture_buildings.RELEASE_PATTERN.fullmatch(release)
    # One day, not two, because the local date can be a day behind UTC
    assert date.fromisoformat(release[:10]) <= date.today() - timedelta(days=1)


@pytest.mark.network
def test_extract_counts_each_building_once(tuvalu_extract):
    connection, _ = tuvalu_extract
    total, unique_ids, countries = connection.sql(
        "SELECT count(*), count(DISTINCT id), list(DISTINCT ISO_Ter1) FROM buildings"
    ).fetchone()
    assert total > 0
    assert unique_ids == total
    assert countries == ["TUV"]


@pytest.mark.network
def test_geopackage_is_in_pacific_projection(tuvalu_extract, tmp_path):
    connection, _ = tuvalu_extract
    geopackage = tmp_path / "buildings.gpkg"
    overture_buildings.write_geopackage(connection, geopackage)

    info = pyogrio.read_info(geopackage, layer="dep_buildings")
    assert info["crs"] == "EPSG:3832"
    assert info["features"] == building_count(connection)


@pytest.mark.network
@pytest.mark.skipif(shutil.which("tippecanoe") is None, reason="needs tippecanoe")
def test_write_outputs_names_files_by_release(tuvalu_extract, tmp_path):
    connection, release = tuvalu_extract
    outputs = overture_buildings.write_outputs(connection, tmp_path, release)

    # The release ends in ".0", which must not be dropped as a file suffix
    assert [output.name for output in outputs] == [
        f"dep_overture_buildings_{release}.gpkg",
        f"dep_overture_buildings_{release}.pmtiles",
    ]
    assert outputs[1].read_bytes()[:7] == b"PMTiles"
    # The temporary FlatGeobuf used to make the PMTiles file is removed
    assert sorted(Path(tmp_path).iterdir()) == sorted(outputs)


@pytest.mark.skipif(shutil.which("tippecanoe") is None, reason="needs tippecanoe")
def test_tiles_keep_all_buildings_in_dense_areas(tmp_path):
    connection = overture_buildings.connect()
    no_eez_parts = gpd.GeoDataFrame({"ISO_Ter1": []}, geometry=[])
    overture_buildings.extract_buildings(connection, "", no_eez_parts)
    # 40,000 buildings about 10 m wide, all inside one zoom 13 tile. Their
    # unique names alone take the tile over tippecanoe's default size limit
    connection.sql(
        """
        INSERT INTO buildings (id, name, geometry)
        SELECT uuid(), md5(x || '-' || y) || md5(y || '-' || x),
               ST_MakeEnvelope(lon, lat, lon + 0.0001, lat + 0.0001)
        FROM (SELECT x, y, 0.004 + x * 0.00017 AS lon, 0.004 + y * 0.00017 AS lat
              FROM range(200) columns(x), range(200) rows(y))
        """
    )
    pmtiles = tmp_path / "buildings.pmtiles"
    overture_buildings.write_pmtiles(connection, pmtiles)

    info = pyogrio.read_info(pmtiles, layer="buildings", ZOOM_LEVEL=13)
    assert info["features"] == building_count(connection)
    assert "id" not in info["fields"]


@pytest.fixture(scope="module")
def tuvalu_extract():
    """DuckDB connection holding Tuvalu's buildings, and the release they came from."""
    release = overture_buildings.newest_settled_release()
    connection = overture_buildings.connect()
    eez_parts = overture_buildings.load_eez_parts()
    overture_buildings.extract_buildings(
        connection, release, eez_parts.loc[eez_parts.ISO_Ter1 == "TUV"]
    )
    yield connection, release
    connection.close()


def building_count(connection) -> int:
    return connection.sql("SELECT count(*) FROM buildings").fetchone()[0]
