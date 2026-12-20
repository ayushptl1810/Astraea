import numpy as np
from pyproj import Transformer
from rasterio.crs import CRS
from rasterio.transform import from_origin
from shapely.geometry import LineString

from backend.pipeline.spill_detection import darkspot, harbours

CRS_UTM = CRS.from_epsg(32611)
TRANSFORM = from_origin(400000, 3700000, 20, 20)  # 500 x 500 px at 20 m = 10 km square


def _breakwater_lonlat():
    """A 2 km breakwater, 5 km east of the origin, drawn in lon/lat like OpenStreetMap returns it."""
    to_lonlat = Transformer.from_crs(CRS_UTM, "EPSG:4326", always_xy=True).transform
    return LineString([to_lonlat(405000, 3696000), to_lonlat(405000, 3694000)])


def test_zone_mask_covers_only_the_buffer_around_the_structure():
    zone = harbours.zone_mask((500, 500), TRANSFORM, CRS_UTM, structures=[_breakwater_lonlat()])

    near = zone[int((3700000 - 3695000) / 20), int((405000 + 300 - 400000) / 20)]  # 300 m off the breakwater
    far = zone[int((3700000 - 3695000) / 20), int((405000 + 2000 - 400000) / 20)]  # 2 km off
    assert near and not far
    assert 0.02 < zone.mean() < 0.15


def test_no_structures_gives_an_empty_zone():
    assert not harbours.zone_mask((50, 50), TRANSFORM, CRS_UTM, structures=[]).any()


def test_overpass_elements_become_lines_and_areas():
    way = {"type": "way", "tags": {"man_made": "breakwater"}, "geometry": [{"lon": 0, "lat": 0}, {"lon": 0.01, "lat": 0}]}
    port = {
        "type": "way",
        "tags": {"landuse": "port"},
        "geometry": [{"lon": 0, "lat": 0}, {"lon": 1, "lat": 0}, {"lon": 1, "lat": 1}, {"lon": 0, "lat": 0}],
    }
    assert harbours._geometry(way).geom_type == "LineString"
    assert harbours._geometry(port).geom_type == "Polygon"


def _sea_with_blob():
    rng = np.random.default_rng(0)
    vv = 10 * np.log10(10 ** (-20 / 10) * rng.gamma(4.0, 0.25, size=(500, 500)))
    vv[250:262, 150:350] -= 7.0  # sharp, strongly damped blob in open water
    return vv, np.ones(vv.shape, bool)


def test_blob_next_to_a_harbour_structure_is_rejected_and_accepted_without_one():
    vv, valid = _sea_with_blob()
    assert any(c["accepted"] for c in darkspot.detect(vv, valid, 20.0)[1])

    exclude = np.zeros(vv.shape, bool)
    exclude[240:270, 340:380] = True  # a mapped structure's buffer touching the blob's east end
    mask, candidates = darkspot.detect(vv, valid, 20.0, exclude)

    assert not mask.any()
    assert any("near_harbour_structure" in c["rejected_because"] for c in candidates)


def test_unreachable_overpass_is_reported_not_silently_skipped(monkeypatch):
    from backend.pipeline.spill_detection.pipeline import _detect_darkspot

    def down(*args, **kwargs):
        raise RuntimeError("Overpass unavailable: 502")

    monkeypatch.setattr(harbours, "enabled", lambda: True)
    monkeypatch.setattr(harbours, "zone_mask", down)
    vv, valid = _sea_with_blob()
    img = np.dstack([vv, vv - 5.0])

    _, _, quality = _detect_darkspot(img, valid, TRANSFORM, CRS_UTM)

    assert quality["harbour_filter"].startswith("unavailable: RuntimeError")
