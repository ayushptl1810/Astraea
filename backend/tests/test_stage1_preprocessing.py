import numpy as np

from backend.pipeline.spill_detection.preprocessing import _azimuth_noise, utm_crs

NOISE_XML = """<noise>
  <noiseAzimuthVectorList count="2">
    <noiseAzimuthVector>
      <swath>IW1</swath>
      <firstAzimuthLine>0</firstAzimuthLine><firstRangeSample>0</firstRangeSample>
      <lastAzimuthLine>99</lastAzimuthLine><lastRangeSample>49</lastRangeSample>
      <line count="2">0 99</line>
      <noiseAzimuthLut count="2">1.0 2.0</noiseAzimuthLut>
    </noiseAzimuthVector>
    <noiseAzimuthVector>
      <swath>IW2</swath>
      <firstAzimuthLine>0</firstAzimuthLine><firstRangeSample>50</firstRangeSample>
      <lastAzimuthLine>99</lastAzimuthLine><lastRangeSample>99</lastRangeSample>
      <line count="2">0 99</line>
      <noiseAzimuthLut count="2">3.0 3.0</noiseAzimuthLut>
    </noiseAzimuthVector>
  </noiseAzimuthVectorList>
</noise>"""


def test_azimuth_noise_applies_each_subswath_block_in_full_res_coordinates(tmp_path):
    calib = tmp_path / "annotation" / "calibration"
    calib.mkdir(parents=True)
    (calib / "noise-s1a-iw-grd-vv-x.xml").write_text(NOISE_XML)

    # a window starting at full-res row 10, col 40, read at native resolution
    scale = _azimuth_noise(str(tmp_path), "VV", (5, 20), 1, row0=10, col0=40)

    assert np.allclose(scale[:, :10], (1.0 + np.arange(10, 15) / 99.0)[:, None])  # IW1 ramps 1 -> 2
    assert np.allclose(scale[:, 10:], 3.0)  # IW2 from range sample 50 on


def test_azimuth_noise_is_neutral_when_product_has_none(tmp_path):
    assert np.all(_azimuth_noise(str(tmp_path), "VH", (3, 4), 1) == 1.0)


def test_utm_zone_for_both_hemispheres():
    assert utm_crs(9.478, 43.248) == "EPSG:32632"  # Ulysse, Corsica
    assert utm_crs(72.8, 18.9) == "EPSG:32643"  # Mumbai
    assert utm_crs(57.7, -20.4) == "EPSG:32740"  # Mauritius
