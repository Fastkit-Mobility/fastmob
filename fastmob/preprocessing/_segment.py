"""Trajectory segmentation: add a per-user ``segment_id`` column without dropping rows."""

from __future__ import annotations

import inspect
import math
from typing import Any

import narwhals as nw
import numpy as np
import pyarrow as pa

from fastmob._core import (
    SegmentConfig,
    segment_trajectory_indexed,
    segment_trajectory_presorted,
    timestamps_ms_all_valid,
)
from fastmob.core.base import unwrap_native
from fastmob.utils._common import (
    TEMPORAL_TRUNCATE_UNITS,
    _as_arrow,
    _build_indexed_user_ranges,
    _build_user_ranges_auto,
    _detect_trajectory_columns,
    _extract_timestamp_arrow,
    _extract_timestamps,
    _factorize_arrow_values,
    _float_arrow,
    _uint32_series,
)

__all__ = [
    "segment",
    "segment_by_angle_change",
    "segment_by_observation_gap",
    "segment_by_speed",
    "segment_by_stop",
    "segment_by_temporal",
    "segment_by_value_change",
]


def segment_by_angle_change(
    traj: Any,
    min_angle: float = 45.0,
    min_speed_kmh: float = 0.0,
    *,
    datetime_col: str | None = None,
    lat_col: str | None = None,
    lng_col: str | None = None,
    uid_col: str | None = None,
) -> Any:
    """Add ``segment_id``, starting a segment where the heading turns by at least ``min_angle`` degrees.

    Points whose incoming speed is below ``min_speed_kmh`` are not evaluated. Same as
    ``segment(traj, method="angle_change", ...)``.

    Parameters
    ----------
    traj:
        Trajectory dataframe in any Narwhals-compatible eager backend.
    min_angle : float, default 45.0
        Minimum change in degrees from the running reference heading to a point's incoming heading.
    min_speed_kmh : float, default 0.0
        Points must reach this incoming speed in km/h to be evaluated.
    datetime_col, lat_col, lng_col, uid_col
        Explicit column name overrides. The function detects the columns when passed None.

    Returns
    -------
    DataFrame
        ``traj`` in its own backend with an unsigned integer ``segment_id`` column added, restarting at ``0`` for each
        user. The row count and order are unchanged.
    """
    config = SegmentConfig(method="angle_change", min_angle_deg=min_angle, angle_min_speed_kmh=min_speed_kmh)
    return _segment_dataframe(traj, config, datetime_col, lat_col, lng_col, uid_col)


def segment_by_observation_gap(
    traj: Any,
    gap_s: float = 3600.0,
    *,
    datetime_col: str | None = None,
    lat_col: str | None = None,
    lng_col: str | None = None,
    uid_col: str | None = None,
) -> Any:
    """Add ``segment_id``, starting a segment where consecutive observations are more than ``gap_s`` seconds apart.

    Same as ``segment(traj, method="observation_gap", ...)``.

    Parameters
    ----------
    traj:
        Trajectory dataframe in any Narwhals-compatible eager backend.
    gap_s : float, default 3600.0
        Start a new segment when the time gap exceeds this many seconds.
    datetime_col, lat_col, lng_col, uid_col
        Explicit column name overrides. The function detects the columns when passed None.

    Returns
    -------
    DataFrame
        ``traj`` in its own backend with an unsigned integer ``segment_id`` column added, restarting at ``0`` for each
        user. The row count and order are unchanged.
    """
    config = SegmentConfig(method="observation_gap", gap_s=gap_s)
    return _segment_dataframe(traj, config, datetime_col, lat_col, lng_col, uid_col)


def segment_by_speed(
    traj: Any,
    speed_kmh: float = 0.0,
    max_speed_kmh: float = math.inf,
    duration_s: float = 300.0,
    *,
    datetime_col: str | None = None,
    lat_col: str | None = None,
    lng_col: str | None = None,
    uid_col: str | None = None,
) -> Any:
    """Add ``segment_id``, bracketing every non-moving run that lasts at least ``duration_s`` seconds.

    A point is moving when its incoming speed lies in ``[speed_kmh, max_speed_kmh]``. Same as
    ``segment(traj, method="speed", ...)``.

    Parameters
    ----------
    traj:
        Trajectory dataframe in any Narwhals-compatible eager backend.
    speed_kmh : float, default 0.0
        Lower speed bound for a moving point in km/h.
    max_speed_kmh : float, default inf
        Upper speed bound for a moving point in km/h.
    duration_s : float, default 300.0
        A non-moving run must last at least this many seconds to bracket a new segment. Shorter runs become part of
        the surrounding segment.
    datetime_col, lat_col, lng_col, uid_col
        Explicit column name overrides. The function detects the columns when passed None.

    Returns
    -------
    DataFrame
        ``traj`` in its own backend with an unsigned integer ``segment_id`` column added, restarting at ``0`` for each
        user. The row count and order are unchanged.
    """
    config = SegmentConfig(method="speed", speed_min_kmh=speed_kmh, speed_max_kmh=max_speed_kmh, duration_s=duration_s)
    return _segment_dataframe(traj, config, datetime_col, lat_col, lng_col, uid_col)


def segment_by_stop(
    traj: Any,
    stop_radius_km: float = 0.2,
    minutes_for_a_stop: float = 20.0,
    no_data_for_minutes: float = 1e12,
    min_speed_kmh: float | None = None,
    *,
    datetime_col: str | None = None,
    lat_col: str | None = None,
    lng_col: str | None = None,
    uid_col: str | None = None,
) -> Any:
    """Add ``segment_id``. Each detected stop gets its own segment between the moving segments around it.

    The stop parameters match `stay_locations`; ``min_speed_kmh=None`` disables end-trimming. Same as
    ``segment(traj, method="stop", ...)``.

    Parameters
    ----------
    traj:
        Trajectory dataframe in any Narwhals-compatible eager backend.
    stop_radius_km : float, default 0.2
        Radius, in km, within which points count as one stop.
    minutes_for_a_stop : float, default 20.0
        Minimum dwell time in minutes for a stop.
    no_data_for_minutes : float, default 1e12
        An observation gap of this many minutes ends a stop.
    min_speed_kmh : float or None, default None
        Speed threshold in km/h for trimming the ends of a stop. Set to ``None`` to disable trimming.
    datetime_col, lat_col, lng_col, uid_col
        Explicit column name overrides. The function detects the columns when passed None.

    Returns
    -------
    DataFrame
        ``traj`` in its own backend with an unsigned integer ``segment_id`` column added, restarting at ``0`` for each
        user. The row count and order are unchanged.
    """
    config = SegmentConfig(
        method="stop",
        stop_radius_km=stop_radius_km,
        stop_minutes_for_a_stop=minutes_for_a_stop,
        stop_no_data_for_minutes=no_data_for_minutes,
        stop_min_speed_kmh=math.inf if min_speed_kmh is None else min_speed_kmh,
    )
    return _segment_dataframe(traj, config, datetime_col, lat_col, lng_col, uid_col)


def segment_by_value_change(
    traj: Any,
    col_name: str,
    *,
    datetime_col: str | None = None,
    lat_col: str | None = None,
    lng_col: str | None = None,
    uid_col: str | None = None,
) -> Any:
    """Add ``segment_id``, starting a segment wherever the value of ``col_name`` changes between consecutive rows.

    Same as ``segment(traj, method="value_change", col_name=...)``.

    Parameters
    ----------
    traj:
        Trajectory dataframe in any Narwhals-compatible eager backend.
    col_name : str
        Column whose changes between consecutive rows start a new segment.
    datetime_col, lat_col, lng_col, uid_col
        Explicit column name overrides. The function detects the columns when passed None.

    Returns
    -------
    DataFrame
        ``traj`` in its own backend with an unsigned integer ``segment_id`` column added, restarting at ``0`` for each
        user. The row count and order are unchanged.
    """
    return _segment_dataframe(
        traj,
        SegmentConfig(method="value_change"),
        datetime_col,
        lat_col,
        lng_col,
        uid_col,
        bucket_col=col_name,
    )


def segment_by_temporal(
    traj: Any,
    mode: str = "day",
    *,
    datetime_col: str | None = None,
    lat_col: str | None = None,
    lng_col: str | None = None,
    uid_col: str | None = None,
) -> Any:
    """Add ``segment_id``, starting a segment whenever the datetime crosses an hour, day, week, month or year boundary.

    Runs the ``value_change`` kernel on the datetime truncated to ``mode``. Same as
    ``segment(traj, method="temporal", mode=...)``.

    Parameters
    ----------
    traj:
        Trajectory dataframe in any Narwhals-compatible eager backend.
    mode : {"hour", "day", "week", "month", "year"}, default "day"
        Calendar unit whose boundaries start a new segment. Weeks start on Monday.
    datetime_col, lat_col, lng_col, uid_col
        Explicit column name overrides. The function detects the columns when passed None.

    Returns
    -------
    DataFrame
        ``traj`` in its own backend with an unsigned integer ``segment_id`` column added, restarting at ``0`` for each
        user. The row count and order are unchanged.
    """
    if mode not in TEMPORAL_TRUNCATE_UNITS:
        raise ValueError(f"unknown temporal mode: {mode!r}; choose from {sorted(TEMPORAL_TRUNCATE_UNITS)}")
    return _segment_dataframe(
        traj,
        SegmentConfig(method="value_change"),
        datetime_col,
        lat_col,
        lng_col,
        uid_col,
        temporal_unit=TEMPORAL_TRUNCATE_UNITS[mode],
    )


def _combine_chunks(array: Any) -> Any:
    return array.combine_chunks() if isinstance(array, pa.ChunkedArray) else array


_MS_PER_DAY = 86_400_000


def _temporal_bucket_ids(df: Any, datetime_col: str, temporal_unit: str) -> Any:
    """Integer ids that change whenever the datetime crosses a ``temporal_unit`` boundary."""
    if temporal_unit != "1w":
        truncated = df.with_columns(nw.col(datetime_col).dt.truncate(temporal_unit).alias(datetime_col))
        return _as_arrow(_extract_timestamps(truncated, datetime_col))
    # Narwhals cannot truncate to weeks. Truncate to the local calendar day, read it as wall-clock time and count
    # Monday-started weeks (the epoch, 1970-01-01, was a Thursday, hence the three-day shift).
    wall_clock = nw.col(datetime_col)
    if getattr(df.schema[datetime_col], "time_zone", None) is not None:
        wall_clock = wall_clock.dt.replace_time_zone(None)
    days = wall_clock.dt.truncate("1d")
    day_ms = np.asarray(_as_arrow(_extract_timestamps(df.with_columns(days.alias(datetime_col)), datetime_col)))
    return pa.array(np.floor_divide(day_ms + 3 * _MS_PER_DAY, 7 * _MS_PER_DAY).astype(np.int64))


def _segment_dataframe(
    traj: Any,
    config: SegmentConfig,
    datetime_col: str | None,
    lat_col: str | None,
    lng_col: str | None,
    uid_col: str | None,
    *,
    bucket_col: str | None = None,
    temporal_unit: str | None = None,
) -> Any:
    """Run one segmentation kernel over every user and return the frame with ``segment_id`` added.

    ``bucket_col`` or ``temporal_unit`` feed the ``value_change`` kernel: the ids it compares are the dense codes of
    that column, or the datetime truncated to that unit.
    """
    df = nw.from_native(unwrap_native(traj), eager_only=True)
    df, datetime_col, lat_col, lng_col, uid_col = _detect_trajectory_columns(
        df,
        datetime_col=datetime_col,
        lat_col=lat_col,
        lng_col=lng_col,
        uid_col=uid_col,
        cast_float_coordinates=True,
    )
    lats_data = _float_arrow(df.get_column(lat_col))
    lngs_data = _float_arrow(df.get_column(lng_col))
    timestamps = _combine_chunks(_extract_timestamp_arrow(df, datetime_col))
    timestamp_array = timestamps
    if (
        isinstance(timestamp_array, pa.TimestampArray)
        and timestamp_array.type.unit == "ms"
        and timestamp_array.null_count == 0
    ):
        # Arrow timestamps store epoch ticks in an Int64 buffer.
        times_ms = timestamp_array.view(pa.int64())
        timestamps_valid = True
    else:
        times_ms = _combine_chunks(_as_arrow(_extract_timestamps(df, datetime_col)))
        timestamps_valid = timestamps_ms_all_valid(times_ms)

    bucket_ids = None
    if bucket_col is not None:
        codes, _ = _factorize_arrow_values(df.get_column(bucket_col), sort=False)
        bucket_ids = _combine_chunks(codes.cast(pa.int64()))
    elif temporal_unit is not None:
        bucket_ids = _combine_chunks(_temporal_bucket_ids(df, datetime_col, temporal_unit))

    # Rows already in time order are read in place; otherwise each user's rows are ordered by time. The contiguous
    # kernel also needs real timestamps (checked here), finite coordinates and grouped users (checked by
    # `_build_user_ranges_auto`). Float uids stay on the indexed route because its factorizer treats -0.0 and 0.0
    # as one user while a run scan sees two.
    ranges = None
    if timestamps_valid and not (uid_col is not None and df.schema[uid_col].is_float()):
        try:
            ranges = _build_user_ranges_auto(df, uid_col, timestamps, coordinates=(lats_data, lngs_data))
        except pa.ArrowNotImplementedError:
            pass  # run-end encoding has no kernel for this uid type (dictionary, string_view, ...)
    if ranges is None:
        ranges = _build_indexed_user_ranges(df, uid_col, timestamps)
    _, indices, ends = ranges

    if indices is None:
        raw_ids = segment_trajectory_presorted(lats_data, lngs_data, times_ms, ends, config, bucket_ids)
    else:
        raw_ids = segment_trajectory_indexed(lats_data, lngs_data, times_ms, indices, ends, config, bucket_ids)

    return df.with_columns(_uint32_series(df, raw_ids).alias("segment_id")).to_native()


def segment(
    traj: Any,
    method: str = "value_change",
    *,
    datetime_col: str | None = None,
    lat_col: str | None = None,
    lng_col: str | None = None,
    uid_col: str | None = None,
    **method_kwargs: Any,
) -> Any:
    """Partition a trajectory into segments using a named algorithm.

    Unlike `simplify`/`filter` (which drop rows), `segment` never changes
    row count: it adds an integer ``segment_id`` column aligned 1:1 with the
    input, restarting at ``0`` for each user. Every shipped method is ported
    from MovingPandas' ``trajectory_splitter.py`` module, adapted to
    fastmob's hard row-preservation contract — where MovingPandas' splitters
    drop short/parked/gap rows entirely (e.g. a ``min_length`` cutoff, or
    every row strictly inside a detected stop), fastmob folds those rows
    forward into a neighboring segment (or, for ``stop``, gives them their
    own bracketed segment) instead of dropping them. This is a deliberate,
    documented semantic difference, not a bug — see each method's Rust
    kernel docstring for the exact adaptation.

    Each user's rows are taken in time order: rows that already are (grouped by user, with finite coordinates and
    real timestamps) are read in place, anything else is regrouped and sorted by time first.

    Parameters
    ----------
    traj:
        Trajectory dataframe in any Narwhals-compatible eager backend.
    method:
        Name of the segmentation algorithm to run. One of
        ``"angle_change"``, ``"observation_gap"``, ``"speed"``, ``"stop"``,
        ``"value_change"`` (default), or ``"temporal"``.
    datetime_col
        Explicit column name overrides. The function detects the columns when passed None.
    lat_col
        Explicit column name overrides. The function detects the columns when passed None.
    lng_col
        Explicit column name overrides. The function detects the columns when passed None.
    uid_col
        Explicit column name overrides. The function detects the columns when passed None.
    **method_kwargs:
        Method-specific parameters. The chosen method ignores keywords it does not accept. Each method is also
        available as its own function (``segment_by_angle_change``, ``segment_by_observation_gap``,
        ``segment_by_speed``, ``segment_by_stop``, ``segment_by_value_change`` and ``segment_by_temporal``) in this
        module.

        - For ``angle_change``, ``min_angle`` (default ``45.0``) sets the minimum change in degrees from the running
          reference heading to a point's incoming heading for a new segment. The method evaluates only points with an
          incoming speed of at least ``min_speed_kmh`` (default ``0.0``) in km/h.
        - For ``observation_gap``, start a new segment when the time gap exceeds ``gap_s`` (default ``3600.0``) in
          seconds.
        - For ``speed``, ``speed_kmh`` (default ``0.0``) and ``max_speed_kmh`` (default ``inf``) bound the incoming
          speed for a "moving" point. The speed must fall in ``[speed_kmh, max_speed_kmh]`` in km/h. A contiguous
          non-moving run must last at least ``duration_s`` (default ``300.0``) seconds to bracket a new segment.
          Shorter non-moving runs become part of the surrounding segment.
        - For ``stop``, ``stop_radius_km`` (default ``0.2``), ``minutes_for_a_stop`` (default ``20.0``),
          ``no_data_for_minutes`` (default ``1e12``), and ``min_speed_kmh`` (default ``None``, disabling end-trimming)
          work as in `stay_locations`. Every row inside a detected stop's window becomes its own segment, bracketed by
          the moving segments before and after it.
        - For ``value_change``, ``col_name`` (required) names the column to check. A change between consecutive values
          starts a new segment.
        - For ``temporal``, ``mode`` (default ``"day"``) accepts ``"hour"``, ``"day"``, ``"week"``, ``"month"``, or
          ``"year"``. The method truncates the datetime column to that bucket length and uses the same kernel as
          ``value_change`` to start a new segment on every bucket change.

    Returns
    -------
    DataFrame
        Input trajectory with an added ``segment_id`` column, in the same
        backend as input.

    Examples
    --------
    >>> import pandas as pd
    >>> import fastmob
    >>> url = fastmob.data.BRIGHTKITE_SAMPLE
    >>> df = pd.read_csv(
    ...     url,
    ...     sep="\\t",
    ...     header=0,
    ...     nrows=5000,
    ...     names=["uid", "datetime", "lat", "lng", "location id"],
    ... )
    >>> df["datetime"] = pd.to_datetime(df["datetime"], errors="coerce")
    >>> df = df.dropna(subset=["uid", "datetime", "lat", "lng"])[
    ...     ["uid", "datetime", "lat", "lng"]
    ... ]
    >>> from fastmob.preprocessing import segment
    >>> segmented = segment(df, method="observation_gap", gap_s=3600.0)
    >>> len(segmented) == len(df)
    True
    >>> "segment_id" in segmented.columns
    True

    References
    ----------
    - [GJH2020] Graser, A., Jankowski, P., & Heistermann, M. (2020).
      MovingPandas. <a href="https://github.com/movingpandas/movingpandas">https://github.com/movingpandas/movingpandas</a>
    """
    methods = {
        "angle_change": segment_by_angle_change,
        "observation_gap": segment_by_observation_gap,
        "speed": segment_by_speed,
        "stop": segment_by_stop,
        "value_change": segment_by_value_change,
        "temporal": segment_by_temporal,
    }
    if method not in methods:
        raise ValueError(f"unknown segment method: {method!r}; choose from {sorted(methods)}")

    if method == "value_change" and method_kwargs.get("col_name") is None:
        raise ValueError("segment(method='value_change') requires a 'col_name' keyword argument")
    segment_by = methods[method]
    accepted = inspect.signature(segment_by).parameters
    return segment_by(
        traj,
        datetime_col=datetime_col,
        lat_col=lat_col,
        lng_col=lng_col,
        uid_col=uid_col,
        **{name: value for name, value in method_kwargs.items() if name in accepted},
    )


for _function in (
    segment,
    segment_by_angle_change,
    segment_by_observation_gap,
    segment_by_speed,
    segment_by_stop,
    segment_by_temporal,
    segment_by_value_change,
):
    _function.__module__ = "fastmob.preprocessing"
del _function
