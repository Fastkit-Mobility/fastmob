from __future__ import annotations

import pyarrow as pa
from fastmob.network import RoadNetwork, match_trajectory


def _network() -> RoadNetwork:
    nodes = pa.table({"node_idx": [0, 1, 2], "lat": [0.0, 0.0, 0.0], "lng": [0.0, 0.001, 0.002]})
    edges = pa.table(
        {
            "from_node": [0, 1, 1, 2],
            "to_node": [1, 0, 2, 1],
            "weight_ds": [10, 10, 10, 10],
            "length_m": [111.0, 111.0, 111.0, 111.0],
        }
    )
    return RoadNetwork.build(edges, nodes)


def test_match_trajectory_returns_arrow_rows_in_input_order():
    matched = match_trajectory(
        pa.table(
            {
                "uid": ["a", "b", "a"],
                "datetime": [0, 0, 60],
                "lat": [0.0, 0.0, 0.0],
                "lng": [0.0001, 0.001, 0.0019],
            }
        ),
        network=_network(),
    )

    assert isinstance(matched, pa.Table)
    assert matched.num_rows == 3
    assert matched.column("match_status").to_pylist() == ["gap_start", "gap_start", "matched"]
    assert all(value is not None for value in matched.column("matched_edge_from").to_pylist())


def test_edge_index_keeps_long_segments_and_both_directions():
    from fastmob._core import EdgeIndex

    index = EdgeIndex([(0.0, -1.0, 0.0, 1.0), (0.0, 1.0, 0.0, -1.0), (1.0, -1.0, 1.0, 1.0)], 1.0)
    assert index.query(0.0, 0.0) == [(0, 0.5, 0.0), (1, 0.5, 0.0)]
    assert EdgeIndex([], 1.0).query(0.0, 0.0) == []


def test_numeric_strings_match_float_coordinates():
    coords = pa.table({"datetime": [0, 60], "lat": ["0.0", "0.0"], "lng": ["0.0001", "0.0011"]})
    numeric = coords.cast(pa.schema([("datetime", pa.int64()), ("lat", pa.float64()), ("lng", pa.float64())]))
    network = _network()
    actual = match_trajectory(coords, network=network)
    expected = match_trajectory(numeric, network=network)
    assert actual.select(actual.column_names[3:]).equals(expected.select(expected.column_names[3:]))
