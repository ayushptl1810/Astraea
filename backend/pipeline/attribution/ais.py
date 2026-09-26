"""MarineCadastre AccessAIS CSV loading, interpolation, and behaviour features."""

import numpy as np
import pandas as pd

from backend.pipeline.attribution.config import Config

REQUIRED = ["MMSI", "BaseDateTime", "LAT", "LON", "SOG", "COG"]
OPTIONAL = ["Heading", "VesselName", "IMO", "VesselType", "Length"]
CARGO_TANKER = range(70, 90)
EARTH_R = 6_371_000.0
EPOCH = pd.Timestamp("1970-01-01", tz="UTC")


def haversine_m(lon1, lat1, lon2, lat2):
    lon1, lat1, lon2, lat2 = map(np.radians, (lon1, lat1, lon2, lat2))
    a = np.sin((lat2 - lat1) / 2) ** 2 + np.cos(lat1) * np.cos(lat2) * np.sin((lon2 - lon1) / 2) ** 2
    return 2 * EARTH_R * np.arcsin(np.sqrt(a))


def _secs(ts) -> np.ndarray:
    return np.asarray((pd.DatetimeIndex(ts) - EPOCH).total_seconds(), dtype=float)


def load_ais(path) -> pd.DataFrame:
    df = pd.read_csv(path, usecols=lambda column: column in REQUIRED + OPTIONAL)
    missing = set(REQUIRED) - set(df.columns)
    if missing:
        raise ValueError(f"AIS CSV missing columns: {sorted(missing)}")
    for column in OPTIONAL:
        if column not in df.columns:
            df[column] = np.nan
    df["BaseDateTime"] = pd.to_datetime(df["BaseDateTime"], utc=True)  # naive = UTC
    # AIS "not available" sentinels: LAT 91, LON 181, SOG 102.3, COG 360
    df = df[df["LAT"].between(-90, 90) & df["LON"].between(-180, 180)].copy()
    df.loc[df["SOG"] >= 102.3, "SOG"] = np.nan
    df.loc[df["COG"] >= 360, "COG"] = np.nan
    df = df.drop_duplicates(["MMSI", "BaseDateTime"])
    return df.sort_values(["MMSI", "BaseDateTime"]).reset_index(drop=True)


def prefilter(df, slick_lon, slick_lat, slick_radius_m, T, cfg: Config) -> dict[int, pd.DataFrame]:
    """Keep tracks that have a fix in the time window and can reach the slick."""
    if T.tzinfo is None:
        T = T.tz_localize("UTC")
    else:
        T = T.tz_convert("UTC")
    window = df[(df["BaseDateTime"] >= T - pd.Timedelta(hours=cfg.max_age_h)) & (df["BaseDateTime"] <= T)]
    reach_m = cfg.max_age_h * 3600 * cfg.max_drift_speed_ms + slick_radius_m
    near = haversine_m(window["LON"].to_numpy(), window["LAT"].to_numpy(), slick_lon, slick_lat) <= reach_m
    keep = window.loc[near, "MMSI"].unique()
    return {
        int(mmsi): group.reset_index(drop=True)
        for mmsi, group in window[window["MMSI"].isin(keep)].groupby("MMSI")
    }


def position_at(track, times) -> tuple[np.ndarray, np.ndarray]:
    """Linearly interpolate track coordinates, returning NaN outside the track span.
    Straight line across AIS gaps: that is the 'went dark and kept going' hypothesis."""
    # ponytail: plain lon interpolation breaks across the antimeridian; irrelevant for India EEZ
    t, query = _secs(track["BaseDateTime"]), _secs(times)
    lon = np.interp(query, t, track["LON"].to_numpy(), left=np.nan, right=np.nan)
    lat = np.interp(query, t, track["LAT"].to_numpy(), left=np.nan, right=np.nan)
    return lon, lat


def behaviour_features(track, cfg: Config) -> dict[str, float]:
    t = _secs(track["BaseDateTime"])
    ais_gap = float(len(t) > 1 and np.diff(t).max() > cfg.gap_min * 60)
    sog = track["SOG"].dropna()
    median = sog.median() if len(sog) else 0.0
    # ponytail: one slow fix is enough; require N consecutive if real AIS proves noisy
    speed_drop = float(median > 1.0 and bool((sog < median * (1 - cfg.speed_drop_frac)).any()))
    cog = np.radians(track["COG"].dropna().to_numpy())
    course_std = 0.0
    if len(cog) > 1:
        resultant = np.hypot(np.cos(cog).mean(), np.sin(cog).mean())
        course_std = float(np.degrees(np.sqrt(-2 * np.log(max(resultant, 1e-12)))))
    vtype = track["VesselType"].dropna()
    is_cargo_tanker = float(len(vtype) > 0 and int(vtype.iloc[0]) in CARGO_TANKER)
    return {
        "ais_gap": ais_gap,
        "speed_drop": speed_drop,
        "course_dev": float(course_std > cfg.course_std_deg),
        "type": is_cargo_tanker,
    }


def gaps(track, cfg: Config) -> list[tuple[str, str]]:
    timestamps = track["BaseDateTime"].reset_index(drop=True)
    indices = np.where(np.diff(_secs(timestamps)) > cfg.gap_min * 60)[0]
    return [(timestamps[i].isoformat(), timestamps[i + 1].isoformat()) for i in indices]
