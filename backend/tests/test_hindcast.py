import numpy as np
import pandas as pd
from shapely.geometry import Point, box

from backend.pipeline.attribution.metocean import constant_readers
from backend.pipeline.forecast import hindcast

T = pd.Timestamp("2025-03-01T12:00:00Z")
SOURCE = (71.0, 19.0)


def test_backtrack_runs_against_the_current():
    lon = np.full(5, 71.2)
    lat = np.full(5, 19.0)
    # 0.2 m/s eastward current: going back in time must move particles west
    LON, LAT = hindcast.backtrack(lon, lat, constant_readers((0.2, 0.0), (0.0, 0.0)), T, hours=6)

    assert LON.shape[0] == 5 and LON.shape[1] == 6 * hindcast.FRAMES_PER_HOUR + 1
    assert np.allclose(LON[:, 0], 71.2)  # frame 0 is the SAR time
    assert np.all(LON[:, -1] < 71.2 - 0.03)  # ~4.3 km west after 6 h
    assert np.allclose(LAT[:, -1], 19.0, atol=1e-3)


def test_bridge_starts_at_source_at_release_and_ends_on_the_seed():
    frames = 6 * hindcast.FRAMES_PER_HOUR + 1
    # synthetic backtracks: straight lines from the seed (frame 0) towards (70.9, 19.05)
    seeds_lon, seeds_lat = np.array([71.2, 71.3]), np.array([19.0, 19.02])
    t = np.linspace(0, 1, frames)
    LON = seeds_lon[:, None] + (70.9 - seeds_lon[:, None]) * t
    LAT = seeds_lat[:, None] + (19.05 - seeds_lat[:, None]) * t

    release_frame, blon, blat, gap_km = hindcast.bridge(LON, LAT, SOURCE)

    for i in range(2):
        k = release_frame[i]
        assert 0 < k <= frames - 1
        assert np.isclose(blon[i, k], SOURCE[0]) and np.isclose(blat[i, k], SOURCE[1])  # released at the fix
        assert np.isclose(blon[i, 0], seeds_lon[i]) and np.isclose(blat[i, 0], seeds_lat[i])  # ends on SAR
        assert np.all(np.isnan(blon[i, k + 1 :]))  # does not exist before its release
    assert np.all(gap_km >= 0)


def test_build_frames_play_forward_and_finish_on_the_sar_slick():
    slick = box(71.18, 18.99, 71.22, 19.01)
    result = hindcast.build(
        slick, constant_readers((0.2, 0.0), (0.0, 0.0)), T, SOURCE,
        lead_hours=6, n_particles=40, display_particles=20, seed=1,
    )

    hours = [frame["hours"] for frame in result["frames"]]
    assert hours == sorted(hours) and hours[-1] == 0 and hours[0] == -6
    final = result["frames"][-1]["points"]
    assert len(final) == 20
    assert all(slick.buffer(1e-4).contains(Point(p)) for p in final)
    assert 0.0 <= result["reconnection"]["within_5km"] <= 1.0
    assert result["method"].startswith("backtrack")


def test_forward_frames_continue_the_same_particles_after_the_sar_pass():
    slick = box(71.18, 18.99, 71.22, 19.01)
    east = constant_readers((0.2, 0.0), (0.0, 0.0))
    result = hindcast.build(
        slick, east, T, SOURCE, lead_hours=6, n_particles=40, display_particles=20, seed=1,
        forward_readers=east, forward_hours=6,
    )

    hours = [frame["hours"] for frame in result["frames"]]
    assert hours == [-6, -4, -2, 0, 2, 4, 6]
    by_hour = {frame["hours"]: np.array(frame["points"]) for frame in result["frames"]}
    assert len(by_hour[6]) == 20
    # same particles, carried east by the current: ~4.3 km (0.04 deg) in 6 h
    assert by_hour[6][:, 0].mean() > by_hour[0][:, 0].mean() + 0.03
    assert result["forwardHours"] == 6



def test_build_records_when_observed_oil_first_appears():
    slick = box(71.18, 18.99, 71.22, 19.01)
    result = hindcast.build(
        slick, constant_readers((0.2, 0.0), (0.0, 0.0)), T, SOURCE,
        lead_hours=6, n_particles=40, display_particles=20, seed=1,
    )
    first = next(frame["hours"] for frame in result["frames"] if frame["points"])
    assert result["observedFromHours"] == first and -6 <= first <= 0
