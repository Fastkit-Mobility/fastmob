from __future__ import annotations

from typing import Any

import narwhals as nw
import numpy as np

from fastmob._core import interpolate_at_indexed, interpolate_at_presorted
from fastmob.core.base import unwrap_native
from fastmob.core.dispatch import DATA_EXTRACTOR
from fastmob.utils._common import (
    _as_arrow,
    _build_user_ranges_auto,
    _detect_trajectory_columns,
    _extract_timestamp_arrow,
    _extract_timestamps,
    _take_uid_values,
    _timestamps_ms_to_datetime_ns,
    _to_native,
)

# Bare extractor supplies numeric timestamps to the interpolation kernel.
# Ordering receives the original Arrow timestamp array separately. lat/lng go
# to Arrow unconditionally.

_INTERPOLATE_AT_METHODS = ("linear", "nearest")


def _query_timestamps_s(at: Any) -> np.ndarray:
    """Normalize a scalar or sequence of timestamp-likes into a float64 seconds-since-epoch array.

    Accepts anything NumPy's ``datetime64`` constructor understands (Python
    ``datetime``, ``numpy.datetime64``, ISO-8601 strings, pandas
    ``Timestamp`` objects, ...) without importing pandas/polars directly
    (forbidden under `fastmob/`, see AGENTS.md).
    """
    values = [at] if isinstance(at, (str, bytes)) or not hasattr(at, "__iter__") else at
    try:
        # NumPy silently wraps dates outside the nanosecond epoch. Parse
        # dates at a wider range first. Integer inputs already denote ns.
        raw = np.asarray(values)
        if raw.dtype.kind in "iu":
            if raw.dtype.kind == "u" and np.any(raw > np.iinfo(np.int64).max):
                raise ValueError("integer timestamp exceeds int64")
            raw = raw.astype("datetime64[ns]")
        wide = np.asarray(raw, dtype="datetime64[us]")
        arr = np.asarray(raw, dtype="datetime64[ns]")
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError("at must contain valid timestamps") from exc
    if np.isnat(arr).any():
        raise ValueError("at must contain valid timestamps")
    seconds = arr.astype("int64").astype("float64") / 1e9
    # Returned query times are rounded to milliseconds and stored in ns.
    limit_ms = np.iinfo(np.int64).max // 1_000_000
    if np.any(arr.astype("datetime64[us]") != wide) or np.any(np.abs(np.rint(seconds * 1000)) > limit_ms):
        raise ValueError("at must contain valid timestamps in the datetime64[ns] range")
    return seconds


def interpolate_at(
    traj: Any,
    at: Any,
    method: str = "linear",
    *,
    datetime_col: str | None = None,
    lat_col: str | None = None,
    lng_col: str | None = None,
    uid_col: str | None = None,
) -> Any:
    """Query each user's interpolated position at one or more timestamps.

    Unlike `fastmob.trajectory.interpolate`, this never changes a
    user's own point count -- it answers "where was this user at time t?"
    independently per user and per query timestamp. A query time outside a
    user's own ``[min(datetime), max(datetime)]`` range is marked invalid
    (``valid=False``, ``NaN`` position) rather than raising, matching this
    codebase's validity-mask convention over exceptions.

    Parameters
    ----------
    traj:
        Trajectory dataframe in any Narwhals-compatible eager backend.
    at:
        A timestamp-like value or a sequence of timestamp-like values. For each user, the function queries all
        timestamps in `at`.
    method:
        ``"linear"`` (default) interpolates position between the two surrounding points. ``"nearest"`` returns the
        closer of the two.
    datetime_col
        Explicit column name overrides. The function detects the columns when passed None.
    lat_col
        Explicit column name overrides. The function detects the columns when passed None.
    lng_col
        Explicit column name overrides. The function detects the columns when passed None.
    uid_col
        Explicit column name overrides. The function detects the columns when passed None.
    Returns
    -------
    DataFrame
        One row per ``(uid, query_time)`` pair (or one row per query
        timestamp when no user column is present), with columns ``uid``
        (when present), ``query_time``, `lat_col`, `lng_col`, and ``valid``.

    Examples
    --------
    >>> import pandas as pd
    >>> import fastmob
    >>> df = pd.DataFrame({
    ...     "uid": [1, 1, 1],
    ...     "lat": [0.0, 1.0, 2.0],
    ...     "lng": [0.0, 0.0, 0.0],
    ...     "datetime": pd.to_datetime(
    ...         ["2020-01-01 00:00", "2020-01-01 01:00", "2020-01-01 02:00"]
    ...     ),
    ... })
    >>> from fastmob.trajectory import interpolate_at
    >>> out = interpolate_at(df, at="2020-01-01 00:30", method="linear")
    >>> bool(out["valid"].iloc[0])
    True
    """
    if method not in _INTERPOLATE_AT_METHODS:
        raise ValueError(f"unknown interpolate_at method: {method!r}; choose from {sorted(_INTERPOLATE_AT_METHODS)}")

    df = nw.from_native(unwrap_native(traj), eager_only=True)
    datetime_col, lat_col, lng_col, uid_col = _detect_trajectory_columns(
        df,
        datetime_col=datetime_col,
        lat_col=lat_col,
        lng_col=lng_col,
        uid_col=uid_col,
    )

    df = df.with_columns(
        nw.col(lat_col).cast(nw.Float64),
        nw.col(lng_col).cast(nw.Float64),
    )

    lats_data = df.get_column(lat_col).to_arrow()
    lngs_data = df.get_column(lng_col).to_arrow()
    timestamps = _extract_timestamps(df, datetime_col)
    timestamp_arrow = _extract_timestamp_arrow(df, datetime_col)
    times_data = DATA_EXTRACTOR.get_ops(df)["extract_data"](timestamps)

    query_times_s = _query_timestamps_s(at)

    uid_values, indices, ends = _build_user_ranges_auto(
        df, uid_col, timestamp_arrow, coordinates=(lats_data, lngs_data)
    )
    if indices is None:
        out_lats, out_lngs, out_valid = interpolate_at_presorted(
            lats_data, lngs_data, times_data, ends, query_times_s, method
        )
    else:
        out_lats, out_lngs, out_valid = interpolate_at_indexed(
            lats_data, lngs_data, times_data, indices, ends, query_times_s, method
        )

    num_users = 1 if uid_values is None else len(uid_values)
    num_queries = len(query_times_s)
    user_positions = np.repeat(np.arange(num_users), num_queries)
    query_time_values = np.tile(query_times_s, num_users)

    result_dict: dict[str, Any] = {}
    if uid_col is not None:
        result_dict[uid_col] = _take_uid_values(uid_values, user_positions)
    result_dict["query_time"] = _timestamps_ms_to_datetime_ns(np.rint(query_time_values * 1000.0))
    result_dict[lat_col] = _as_arrow(out_lats)
    result_dict[lng_col] = _as_arrow(out_lngs)
    result_dict["valid"] = _as_arrow(out_valid)

    return _to_native(result_dict, df)


interpolate_at.__module__ = "fastmob.trajectory"
