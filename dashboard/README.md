# Power BI handoff

The owner confirmed that the two supplied Power BI builds use the same analytical data. Both report definitions contain the same five page names and model table inventory. The first archive contains an embedded model. The second carries a remote semantic-model connection. The binaries and full exported PDF remain in the source workspace because the connection metadata and embedded data require review for public redistribution and the report uses legacy scoring and accuracy terminology.

![Original Power BI confidence and height coverage charts](screenshots/coverage.png)

The screenshot is a crop of the coverage cards from the Overview page of the supplied PDF. It keeps the original displayed values. The exact counts and coverage percentages are in the [global summary](../analysis/global_summary.json).

## Observed report design

| Report page | Verified from report definition and export |
| --- | --- |
| Overview | Corpus counts, geometry validity, Location summaries and field-coverage charts |
| Geography | Geographic and density analysis with region and tile slicers |
| Accuracy | Agreement, IoU and distance summaries, with Microsoft reference metrics shown alongside them in the legacy report |
| Trust Score | Legacy composite and component displays, omitted from the evidence-based handoff |
| Data Quality | Field coverage, invalid geometry, tile volume and validation views |

The definitions show page navigation, slicers and references to measures including `Total Building Records`, `Confidence Coverage %`, `Geometry Validity %`, `Average IoU` and `Average Centroid Distance`. The PDF shows one map visual unavailable in export. The packaged report layouts do not establish the DAX formulas, active relationship direction or interactive drill-through behavior. No standalone DAX, Power Query, or PBIP source was available for verification.

## Model for a clean rebuild

| Grain / table | Link and use |
| --- | --- |
| Partition fact, `tile_stats` | Use `file_id` within a run. Use the canonical key strings from `file_stats` for historical location and QuadKey dimensions. |
| Window dimension, based on `osm_window_selection` | One row per `window_id`. Link its `file_id` to the partition inventory. |
| Window summary and quality facts | Join by `window_id`. Show both source counts, coverage ratio, agreement and cleaning counts. |
| Sensitivity fact | Join many rows to `window_id`, and filter by gate and area band. |
| Local match-pair fact | Join many rows to `window_id` after Phase 4 regenerates the file. Use it for IoU and distance distributions. |
| QuadKey exceptions and shared keys | Keep as separate views with explicit key grain. Use a key bridge only where needed, and avoid joining partition facts on the QuadKey alone. |
| Grid, coverage and shape profiles | Use their native keys and grain, independently of partition and matching measures. |

For a rebuild, calculate record-weighted corpus coverage as valid counts divided by record count, and keep mean valid confidence as a separate measure. Geometry validity and missing-field coverage have different definitions. Gate comparisons by the observed coverage class and keep both agreement denominators visible. Place any Microsoft evaluation metrics on a separately attributed reference page.

Use the dashboard flag for display gating and the documented comparability band for the comparable-window analysis. A proposed drill-through can carry `file_id` to a partition detail page or `window_id` to a validation detail page. The formulas, relationship directions and drill-through behavior require interactive validation in a portable Power BI build. [Data dictionary](../docs/data_dictionary.md) · [Validation method](../docs/validation_methodology.md)
