# Data dictionary

Read identifiers as text unless specified. Location labels come from Microsoft. `file_id` is an integer assigned from the sorted input tree and is valid within a specific run. QuadKeys are strings of digits 0–3 and may start with zero. Use Phase 1’s `file_stats.csv` for canonical historical strings. Coverage columns ending in `_pct` are on a 0–100 scale. IoU, area ratios, z-scores, rank correlations and confidence values are dimensionless. Counts are integers even where an optional CSV column displays an integer as a float. Blank values denote unavailable or inapplicable values where specified. [Historical formatting caveats](evidence_notes.md)

## Inventory, grain and keys

| File | Grain and key | Producer |
| --- | --- | --- |
| [sample_manifest.csv](../data/sample_manifest.csv) | Selected upstream link row, `Url` | Recorded Microsoft link selection |
| [file_stats.csv](../analysis/file_stats.csv) | One scanned partition, `file_id` | Phase 1 |
| [global_summary.json](../analysis/global_summary.json) | One corpus document | Phase 2 summary |
| [duplicate_summary.json](../analysis/duplicate_summary.json) | One corpus duplicate audit document | Phase 2 hash checks |
| [file_stats_enriched.csv](../analysis/file_stats_enriched.csv) | One scanned partition, `file_id` | Phase 2 enrichment |
| [tile_stats.csv](../analysis/tile_stats.csv) | One scanned partition, `file_id` | Phase 5 partition profiling |
| [tile_anomalies.csv](../analysis/tile_anomalies.csv) | One flagged partition. `(region, manifest_qk)` is unique in this snapshot. A future run may require a partition identifier. | Phase 5 flags |
| [quadkey_mismatch_resolution.csv](../analysis/quadkey_mismatch_resolution.csv) | One exception per `(region, fname)` | Historical mismatch investigation and integrity annotation |
| [shared_quadkey_tiles.csv](../analysis/shared_quadkey_tiles.csv) | One shared key, `qk` | Historical intersection of manifest keys across Location labels |
| [osm_window_selection.csv](../analysis/osm_window_selection.csv) | One selected window, `window_id` | Phase 3 result-blind selection |
| [osm_fetch_log.csv](../analysis/osm_fetch_log.csv) | Latest logged attempt per `window_id` | Phase 3 acquisition |
| [osm_validation_summary.csv](../analysis/osm_validation_summary.csv) | One window result, `window_id` | Phase 4 primary matching |
| [osm_quality_profile.csv](../analysis/osm_quality_profile.csv) | One window with an available OSM response, `window_id` | Phase 4 input and cleaning counts |
| [osm_sensitivity.csv](../analysis/osm_sensitivity.csv) | One window × distance × area band, `(window_id, dist_m, area_ratio_filter)` | Phase 4 gate and band comparisons |
| `osm_match_pairs.csv` (local output) | One assigned pair at 5 m, no exported unique pair identifier | Phase 4 primary match attributes |
| [conf_by_area.csv](../analysis/conf_by_area.csv) | One area bucket, `area_bucket` | Phase 5 sample, valid confidence |
| [coverage_by_area.csv](../analysis/coverage_by_area.csv) | One area bucket, `area_bucket_all` | Phase 5 sample, all rows |
| [conf_within_tile.csv](../analysis/conf_within_tile.csv) | One eligible sampled partition, `(region, file_id)` | Phase 5 rank correlations |
| [spatial_grid.csv](../analysis/spatial_grid.csv) | One occupied 0.5° cell, `(gx, gy)` | Phase 5 sample grid |
| [kmeans_clusters.csv](../analysis/kmeans_clusters.csv) | One fitted cluster, `cluster` | Phase 5 seeded morphology clustering |
| [height_area.csv](../analysis/height_area.csv) | One positive height band, `height` | Phase 5 height-area profile |
| [findings.json](../analysis/findings.json) | One document of Phase 5 findings | Phase 5 summary |

## Source and per-record fields

- **Manifest** · `Location` is the upstream label, `QuadKey` is the upstream partition key, `Url` is the public compressed partition URL, `Size` is the upstream formatted size, and `UploadDate` is the upstream date. `TotalPartitionsAvailable` and `DataSufficiencyTier` record the downloader’s count and categorization of available links in the source index.
- **Source Feature** · `geometry` is a GeoJSON geometry in longitude/latitude degrees. `properties.confidence` is the model field and `properties.height` is height in metres. Sentinel rules are in the [methodology](methodology.md).
- **Local `buildings_sample.parquet`** · One sampled input position whose geometry processing completes. `region`, `file_id`, `qk_derived` preserve provenance. `geom_type`, `n_verts`, `n_parts`, and `ring_ok` record shape structure. `area_m2`, `perim_m`, `compactness`, `elongation`, `lon`, and `lat` record morphology and the vertex-mean representative point. `height` and `confidence` retain parsed values including numeric sentinels. The output has no standalone per-building ID.

## Partition and corpus fields

| Fields | Meaning |
| --- | --- |
| `file_id`, `region`, `fname` | Run-scoped integer, upstream Location label and gzip basename |
| `gz_bytes`, `raw_bytes` | Compressed file bytes and sum of decoded input line lengths |
| `n_records`, `n_malformed`, `n_no_geometry`, `prop_keysets` | Lines, invalid/non-object JSON, empty/missing coordinates as counted by the geometry path, and JSON property-keyset frequencies |
| `height_missing`, `height_neg1`, `height_neg_other`, `height_zero`, `height_pos` | Height outcome counts. `height_sum`, `height_sumsq`, `height_min`, `height_max`, `height_hist` summarize positive height in metres or squared metres where applicable. |
| `conf_missing`, `conf_neg1`, `conf_neg_other`, `conf_zero`, `conf_in01`, `conf_gt1` | Confidence outcome counts. `conf_in01` excludes zero. `conf_sum`, `conf_sumsq`, `conf_min`, `conf_max`, `conf_hist` summarize valid confidence. |
| `gt_Polygon`, `gt_MultiPolygon`, `gt_other`, `gt_missing` | Input geometry type counters. Historical code increments other types in two processing branches. |
| `n_invalid`, `n_empty`, `n_unclosed`, `n_few_pts`, `n_zero_area`, `n_multi_ring`, `n_nonfinite_coord`, `n_bad_ring` | Validity, emptiness, closure, undersized rings, zero calculated area, multiple rings, rejected coordinates, and geometry-processing exceptions. Criteria can overlap and some counters are per ring. |
| `verts_sum`, `verts_min`, `verts_max`, `area_sum`, `area_sumsq`, `area_min`, `area_max`, `area_hist`, `perim_sum` | Exterior-ring aggregate count and morphology. Area is m², its squared moment m⁴ and perimeter metres. |
| `lon_min`, `lon_max`, `lat_min`, `lat_max` | Approximate bounds in degrees. Empty inputs can retain initialization sentinels in the historical exports. |
| `qk_mode`, `qk_mode_n`, `qk_hist`, `manifest_qk` | Modal derived key, count supporting it, JSON key counts, and recorded manifest label. Historical downstream representations may differ. |
| `n_geom_dup_within` | Reserved Phase 1 count initialized to zero. Phase 2 computes the duplicate results from hash arrays. |
| `conf_valid`, `conf_valid_pct`, `conf_mean_valid`, `height_valid_pct`, `conf_sentinel_pct`, `invalid_pct` | Valid-confidence count, valid-confidence coverage, conditional mean, positive-height coverage, confidence sentinel rate and invalid geometry rate |
| `mean_area_m2`, `mean_verts`, `density_per_km2` | Area and vertices normalized by records with a denominator floor of one, and records per approximate bounding-box km² |
| `conf_z`, `log_density`, `density_z` | Z-score of conditional confidence mean, base-10 log density, and z-score of log density. Anomaly fields use the same definitions. |

`global_summary.json` rolls up partition counts and extents, geometry/property tallies, conditional confidence and height moments, histograms and approximate percentiles, validity, derived-key frequencies, and historical manifest comparison. `elapsed_sec` refers to summary generation. The original Python JSON export uses `Infinity` as the open upper histogram edge. Standard-only JSON readers require a compatible parser or a local conversion that retains the meaning of the open edge.

`duplicate_summary.json` records hashes present, exact groups, records in groups, extra records beyond the first in each group, adjacent cross-region hash pair summaries, within-file duplicate count, and corresponding centroid-hash group and excess counts. `*_pct` uses the hashed population as denominator.

## QuadKey provenance fields

`region`, `fname`, `n`, `manifest_qk`, and `derived_qk` identify the partition, its line count and both attributions. This export abbreviates `fname`. Join it only through a unique basename prefix within the same Location. `n_candidates_full_table`, `manifest_ambiguous`, `resolved_qk_by_size`, `resolved_matches_derived`, `resolved_matches_manifest`, and `size_distance_pct` record the candidate count, ambiguity, size-based resolution, equality flags and percent distance from the declared size. The `montenegro_qk120233212_*` and `manifest_empty_ms_*` columns record status, explanatory notes, bbox in longitude/latitude degrees and provenance for the integrity check. Shared keys record `regions` (a delimited list), `n_files`, `extent_overlap` (partition-bounds intersection flag) and `total_records`.

## Validation fields

- **Selection** · `window_id`, `file_id`, `region`, `quadkey` and `macro` identify the selection and stratum geography. `lon0`, `lat0`, `lon1`, `lat1` give bbox edges in degrees. `tile_density_per_km2`, `tile_conf_valid_pct`, `tile_n_records` and `ms_sample_in_window` record selection inputs.
- **Fetch log** · `status`, window and partition labels, `bbox`, `endpoint` and `query` record the acquisition. `retrieved_at_utc` and `osm_timestamp_base` use UTC. `osm_ways`, `osm_relations`, `n_elements`, `bytes`, `elapsed_sec` and `sha_note` provide counts, response size, duration and a local provenance note. The historical note is not a checksum.
- **Window summary** · `ms_count`, `ms_invalid_excluded`, `osm_count`, `candidate_pairs`, `ambiguous_ms`, `matched`, `unmatched_ms`, `unmatched_osm` count available, excluded, candidate and assigned objects. `ambiguous_ms` counts Microsoft objects with more than one candidate. `osm_agreement_pct_of_ms`, `osm_agreement_pct_of_osm`, `coverage_ratio` and `osm_coverage_ok` use the [validation definitions](validation_methodology.md). `iou_*` are overlap statistics, `cent_dist_*` metres, `area_ratio_*` OSM area divided by Microsoft area. `agreement_by_conf` and `agreement_by_area_m2` contain JSON mappings from bucket labels to `[matched, eligible, percent]`. Other fields record keys, tile attributes, base timestamp and window status.
- **Quality profile** · `ms_in_window`, `ms_invalid`, `ms_records_in_file` describe the Microsoft input. `ways_raw`, `relations_raw`, `way_invalid`, `way_too_few_pts`, `rel_unassembled`, `rel_with_inner`, `rel_assembled`, and `osm_polygons` count raw or cleaned features and processing events. A repair attempt followed by rejection can increment an invalid counter twice. The OSM base timestamp is recorded per window.
- **Sensitivity** · `dist_m` is the candidate radius. `area_ratio_filter` names an OSM/MS filter band. `matched` is the assigned count before the area filter, repeated for each band. `matched_with_area_ratio` counts assignments within the band. `iou_mean_all_matches` is the mean before filtering. Source counts repeat per window.
- **Local pairs** · `window_id` and `region` identify the window. `ms_confidence`, `ms_height`, and `ms_area_m2` describe the Microsoft footprint, including source sentinels for retained attributes. `iou`, `cent_dist_m`, and `area_ratio` describe individual pair agreement.

## Sampling and analytical profiles

- **Confidence by area** · `n` counts valid confidence within each m² bucket. `conf_mean`, `conf_median`, `conf_p10` and `share_below_0_9` describe the conditional distribution. The share is 0–1.
- **Coverage by area** · `n` counts all sampled records in each m² bucket. `conf_valid`, `height_valid`, `conf_cov_pct` and `height_cov_pct` record availability, with `n` as denominator.
- **Within-tile confidence** · `n_conf`, `rho_log_area_conf`, `rho_verts_conf` and `conf_mean` record sample size, the two Spearman correlations and conditional mean.
- **Spatial grid** · `gx` and `gy` are integer floor indices of longitude and latitude divided by 0.5°. `n_sample`, `conf_valid`, `conf_sum`, `area_sum` (m²), `height_valid`, `conf_mean` and `conf_cov_pct` summarize each cell.
- **Morphology clusters** · `cluster`, `n`, `area_median_m2`, `compactness_median`, `elongation_median`, `verts_median`, `conf_cov_pct`, `height_cov_pct`, and `conf_mean` record fitted label, membership and shape or coverage summaries. Cluster IDs are scoped to a fit.
- **Height by area** · `height` is the height-band label in metres, with `n`, `area_median` and `area_mean` as the in-band count and footprint area summaries in m².
- **Findings** · JSON scalars summarize morphology distributions, conditional confidence correlations, partition z-score counts, grid occupancy and sample height metrics. Names starting with `tiles_with_conf` describe within-tile sample eligibility and `n_tiles_conf_ge100` describes the separate partition-level z-score reference defined using more than 100 valid values.

[Methodology](methodology.md) · [Lineage](data_lineage.md)
