# How Fastkit-Mobility is fast

**Question.** Why can the same measure take seconds in one library and milliseconds in another, and what does that mean for how I write my code?

Most mobility libraries keep one Python object per person or per trajectory. They loop over those objects in pandas `groupby`/`apply` calls and compute one distance at a time in Python. Most of the time goes to creating, sorting and copying objects, with little spent on arithmetic. Fastkit-Mobility stores the data in flat columns and computes in parallel in Rust. The steps below explain the difference. See the [benchmarks page](benchmarks.md) for timings.

## The path of one call

<div class="figure">
<img src="../assets/paper/fig-call-path.svg" alt="Dataframes from any supported library go through six steps. The library validates columns, converts user IDs to integers and indexes row ranges by user. A parallel Rust kernel does the computation before the library returns the result in the original dataframe type.">
</div>
<p class="figure-caption">Almost every public function follows the same six steps. Figure from the Fastkit-Mobility paper.</p>

1. **Validation.** Narwhals reads your pandas, Polars or PyArrow dataframe through one code path. Columns are found by name or guessed (`uid`, `datetime`, `lat`, `lng`), and their types are checked once.
2. **Factorization.** Fastkit-Mobility converts string or arbitrary user IDs into dense integers to avoid all string comparisons in the core.
3. **User index.** If the table is already grouped by user and sorted by time, each user is just a range of rows. Otherwise the table is regrouped and sorted once. Either way the core sees a list of `start:end` ranges.
4. **Rust kernel.** The kernel runs over the ranges in parallel across users. Distance kernels use SIMD haversine where the build enables it. There is no per-point Python.
5. **Arrow crossing.** The library normalizes numeric columns to Arrow and passes the buffers to the core without copying columns that are already Arrow.
6. **Return.** The result has the same dataframe type as the input. Pass pandas and get pandas back, or pass Polars and get Polars back.

## Two ways a table can arrive

| Case | What happens | What you can do |
| --- | --- | --- |
| **Presorted** | Rows are already grouped by user and sorted by time. Ranges are read straight from the table. | Sort once when you load the data, then call as many measures as you like. |
| **Indexed** | Rows are in any order. The library builds the ranges (a sort) before computing. | Nothing; it works, with a one-off cost per call. |

If you call many functions on the same data, sorting once yourself and keeping the table sorted gives the presorted speed for all of them.

## Row ranges and the compute kernel

<div class="figure">
<img src="../assets/diagrams/indexed_ranges_workflow.svg" alt="Workflow that collects the row range of each user and passes the ranges to the compute kernel.">
</div>

<div class="figure">
<img src="../assets/diagrams/individual_workflow_optimization.svg" alt="The parallel kernel processes the row ranges for each user and returns one row per user for an individual measure.">
</div>

## The cost of a pandas loop in angle-change segmentation

The segmentation walkthrough below comes from two posts on the author's blog, which dig into the code of other libraries line by line: [Why is Fastkit-Mobility so much faster than movingpandas?](https://gustavohsantos.com/blog/why-fastkit-mobility-is-so-much-faster-than-movingpandas/) and [Why fastkit-mobility is so much faster than scikit-mobility?](https://gustavohsantos.com/blog/why-fastkit-mobility-is-so-much-faster/).

For angle-change segmentation, movingpandas creates a trajectory object per user. It splits each trajectory in Python and copies the pieces into new objects. In the author's timings, this bookkeeping took most of the time and the angle arithmetic took very little.

<div class="figure">
<img src="../assets/blog/mpd-movingpandas_breakdown.webp" alt="Stacked bar showing where a movingpandas segmentation spends its time: creating and copying trajectory objects dominates the actual splitting.">
</div>
<p class="figure-caption">Where the time goes in a Python-object segmentation. Figure from the blog post above, © Gustavo H. Santos.</p>

<div class="figure">
<img src="../assets/blog/mpd-data_layout.webp" alt="Diagram contrasting one Python object per trajectory with flat column arrays plus per-user row ranges.">
</div>
<p class="figure-caption">One object per trajectory against flat arrays with row ranges. Figure from the blog post above, © Gustavo H. Santos.</p>

The same call in Fastkit-Mobility is one function over the whole table:

```python
from fastmob.preprocessing import segment

segmented = segment(day, method="angle_change", min_angle=45)  # adds a segment_id column
```

Fastkit-Mobility uses the same segment boundaries as the movingpandas angle-change splitter. Movingpandas drops short pieces. In Fastkit-Mobility, `segment` assigns a segment even to rows in short pieces and never drops rows. See [Cleaning and segmentation](../learn/clean-and-segment.md).

## Dataframe preparation and reuse

- Keep the data as a dataframe and call the function once for all users to avoid looping over them yourself.
- Sort by user and time once, after loading.
- Reuse the result of expensive steps (staypoints, road graphs) instead of recomputing them per function.
- Speed-ups depend on the data, the machine and whether the input is sorted. See [how the comparisons are made](benchmarks.md#setup).

See also: [Architecture and design limits](../learn/architecture.md).
