# Stops and locations

**Question.** Where did each person actually stay, which places do they return to, and what are those places for?

This page explains the concepts and the typed hierarchy built on them. To detect stops on real data, open [Clean noisy GPS data and find stops](clean-and-detect-stops.md).

## Concepts

| Term | Meaning |
| --- | --- |
| Staypoint | A stop lasting at least `minutes_for_a_stop` minutes within `spatial_radius_km` of the arrival point. |
| Location | A place a person returns to, found by clustering their staypoints. Location ids are per person. |
| Activity | A staypoint long enough to count as an activity, as opposed to a pause during travel (`create_activity_flag`, default 15 minutes). |

## The hierarchy

The hierarchy begins with position fixes. It groups them into staypoints and represents movement between staypoints as triplegs. Triplegs combine into trips. Trips that return to the same location form tours. Each level is a typed dataframe (`Positionfixes`, `Staypoints`, `Triplegs`, `Trips`, `Tours`). See [data structures](../reference/data-structures.md) for each level's columns.

```python
from fastmob import Positionfixes

fixes = Positionfixes(traj)
staypoints = fixes.generate_staypoints(minutes_for_a_stop=20, spatial_radius_km=0.2)
locations, assigned_staypoints = staypoints.generate_user_locations(epsilon_km=0.2)
labeled_locations = locations.identify(assigned_staypoints)
```

For each person, `identify` labels the location with the most **night-time dwell** (22:00 to 06:00) as `home`. It labels the other location with the most **weekday daytime dwell** (Monday to Friday, 08:00 to 18:00) as `work` and labels all remaining locations `other`. The hours use the data's own time zone and the labels depend on time spent, regardless of how many visits a person makes. [`home_location` and `work_location`](individual-and-collective-measures.md) count check-ins instead, so on the same data they can disagree. Treat the labels as hypotheses and check them against local time and your own knowledge of the data.

[Build the trajectory hierarchy](trajectory-hierarchy.md) runs the same calls on GeoLife GPS traces and shows each table.

<div class="figure">
<img src="../assets/paper/fig-data-model.svg" alt="One GeoLife user in six panels on a Beijing map: positionfixes, staypoints, locations, triplegs, trips and tours, each with the method that derives it and its count.">
</div>
<p class="figure-caption">The hierarchy for one GeoLife user: each entity is derived from the one before it. Map © <a href="https://www.openstreetmap.org/copyright">OpenStreetMap contributors</a>. Figure from the Fastkit-Mobility paper.</p>

## Choices that change your results

- **Duration and radius.** Shorter minimum durations detect more stops, including shorter ones. A larger radius merges nearby places.
- **Silence limit** (`no_data_for_minutes`): without it, a device that stops recording at a place can produce a stay lasting days. With the limit set, a recording gap longer than the limit discards any stay in progress entirely. This can also discard real stays that coincide with recording gaps.
- **Cluster scale.** In the typed API, use `epsilon_km` in `generate_user_locations`. In the functional API, use `cluster_radius_km` in `cluster`. The radius chooses only the size of the H3 hexagonal grid. `cluster` places stops on that grid and joins occupied cells that touch. Places are approximate, and a chain of touching cells becomes one location. Pass `h3_resolution` to choose the grid explicitly.

## Related API

[`stay_locations`](../reference/preprocessing.md#fastmob.preprocessing.stay_locations) ·
[`cluster`](../reference/preprocessing.md#fastmob.preprocessing.cluster) ·
[`identify_locations`](../reference/preprocessing.md#fastmob.preprocessing.identify_locations) ·
[`create_activity_flag`](../reference/preprocessing.md#fastmob.preprocessing.create_activity_flag) ·
[`Positionfixes`](../reference/data-structures/positionfixes.md) ·
[`Staypoints`](../reference/data-structures/staypoints.md) (`generate_staypoints`, `generate_user_locations`) ·
[`Locations`](../reference/data-structures/locations.md) (`identify`) ·
[`Triplegs`](../reference/data-structures/triplegs.md) ·
[`Trips`](../reference/data-structures/trips.md) ·
[`Tours`](../reference/data-structures/tours.md)
