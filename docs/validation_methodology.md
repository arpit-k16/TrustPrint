# OpenStreetMap validation

## Window selection and retrieval

[Phase 3](../analysis/phase3_osm_fetch.py) uses partitions with at least 1,000 Microsoft records. A rank-based density tertile and three confidence classes define the strata. A partition below 1% confidence coverage enters the no-confidence class. Among the remaining partitions, the conditional mean is split at the median. Seed 42 and a regional cap guide selection, with a density-based top-up in unrepresented macro regions. A 0.05° × 0.05° cell containing the median sample longitude and latitude qualifies if at least 20 sampled records fall within the cell. OSM matches play no part in selecting the cell.

Overpass queries public `building` ways and relations. The historical run used an Overpass-compatible `maps.mail.ru` endpoint after other endpoints were unreachable or unsuitable in the original environment. The [fetch log](../analysis/osm_fetch_log.csv) records bbox, query, endpoint, retrieval time and OSM replication timestamp. Phase 3 paces requests, retries selected HTTP and connection failures, and treats incomplete payloads as failures. Cache skips require both a successful log entry and the local response. Fresh API results can change with time. [Endpoint configuration](reproducibility.md)

## Geometry and matching

1. Read the original Microsoft partition and keep polygons whose exterior vertex means fall in the half-open window bbox. Count and exclude invalid or zero-area polygons from matching.
2. Build OSM polygons from ways and assembled relation outer rings. Close open way rings, attempt `buffer(0)` on invalid OSM polygons, and discard empty/zero-area outputs. The implementation counts relations with inner rings and omits those holes from the geometry.
3. Apply a common local projection at the window centre. Build a Shapely STRtree over OSM polygon centroids and collect candidates within the metric distance gate of each Microsoft polygon centroid.
4. Compute intersection over union as intersection area divided by union area. Sort candidate pairs by descending IoU and greedily accept each unused pair. The 5 m primary run accepts zero-IoU candidates if they survive the distance gate and the one-to-one assignment. It applies no minimum IoU or area-ratio condition.
5. Recompute candidates and matches at 3 m and 10 m. For each distance, count how many assigned pairs pass each OSM-to-Microsoft area ratio band `[0.5, 2.0]`, `[2/3, 1.5]`, and `[0.8, 1.25]`. Area filtering is post-assignment.

## Reading the results

| Indicator | Definition |
| --- | --- |
| Microsoft-sided agreement | Assigned pairs divided by valid Microsoft polygons in the window |
| OSM-sided agreement | Assigned pairs divided by usable OSM polygons in the window |
| Coverage ratio | OSM polygon count divided by Microsoft polygon count |
| Dashboard coverage flag | `osm_coverage_ok = 1` for a ratio of at least 0.3, with missing denominator left blank |
| Evidence comparability | Both sides populated, with OSM/Microsoft count ratio in `[0.5, 2.0]` |
| Sparse OSM | Both sides populated with ratio below 0.5 |

The 0.3 flag and 0.5–2.0 comparability band serve different purposes. A zero OSM count makes OSM-sided agreement undefined and the stored summary leaves match metrics blank for an empty side. An `ok` status indicates both layers reached the matching stage. It does not certify coverage or correctness.

OSM is an independent reference layer. Counts depend on local mapping, dates, definitions and geometry assembly. Report agreement in the observed windows, and leave unmatched records unclassified. [Limitations](limitations.md) · [Results and discrepancies](key_findings.md)
