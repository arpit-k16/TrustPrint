# Data lineage

```mermaid
flowchart LR
    A["Sample manifest and Microsoft gzip"] --> B["Phase 1"]
    B --> C["file_stats.csv and per-partition scratch"]
    C --> D["Phase 2"]
    D --> E["Corpus summary, duplicate audit, enriched stats"]
    D --> F["Consolidated sample Parquet"]
    E --> G["Phase 3"]
    F --> G
    G --> H["Frozen selection, fetch log, OSM responses"]
    H --> I["Phase 4"]
    E --> I
    A --> I
    I --> J["Window summary, sensitivity, cleaning profile and pairs"]
    E --> K["Phase 5"]
    F --> K
    K --> L["Coverage, tile flags, grid and clusters"]
    C --> M["QuadKey investigation"]
    M --> N["Mismatch and shared-key tables"]
    J --> O["Reviewed Power BI handoff"]
    L --> O
    N --> O
```

| Producer | Typical inputs | Runtime outputs beneath `analysis/` |
| --- | --- | --- |
| Phase 1 | `building_footprints_sampled/sample_manifest.csv` and gzip | `file_stats.csv`, `tmp/samp*.parquet`, `tmp/f*.geom.npy`, `tmp/f*.cen.npy`, optional diagnostic JSONL |
| Phase 2 | Phase 1 stats and scratch | `global_summary.json`, `duplicate_summary.json`, duplicate detail CSVs, `file_stats_enriched.csv`, `buildings_sample.parquet` |
| Phase 3 | Enriched stats and Parquet or frozen selection | `osm_window_selection.csv`, `osm_fetch_log.csv`, `osm_raw/<window_id>.json` |
| Phase 4 | Frozen/regenerated selection, enriched stats, gzip and raw OSM | `osm_validation_summary.csv`, `osm_match_pairs.csv`, `osm_sensitivity.csv`, `osm_quality_profile.csv` |
| Phase 5 | Enriched stats and Parquet | Coverage, within-tile correlations, tile stats/anomalies, grid, morphology clusters, height-area profiles and findings |
| QuadKey investigation | File statistics, sampled manifest, full Microsoft link metadata, local partition state | `quadkey_mismatch_resolution.csv`, `shared_quadkey_tiles.csv`. The bundled resolver updates integrity fields on an existing mismatch CSV. |

`file_id` ties the recorded partition-level tables together within one run. `window_id` ties together the four validation export types and the selection, and selection `file_id` ties a validation window to a partition. File IDs can change with input inventory changes. Keep keys and units explicit when refreshing the dashboard. [Dictionary](data_dictionary.md) · [Reproduction guide](reproducibility.md)
