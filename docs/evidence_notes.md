# Evidence notes

The latest preprocessing report and the stored analytical exports informed this handoff. The StatGenius Round 1 idea submission provided the competition framing and intended audience. The pitch proposed GeoPandas-based processing, a composite score and an accuracy estimate. The implementation shown here uses separate evidence indicators, a Python and Shapely pipeline, and a bounded cross-layer comparison. The original notes, report and proposal remain in the source workspace. The proposal contains participant details.

| Issue | Recorded evidence and interpretation |
| --- | --- |
| Validation denominators | The window summary has 19 rows, with 18 `ok` and one `empty_side`. The comparable subset sums to 41,613 assignments and the full non-empty set to 42,588. These are two distinct scopes. |
| Liechtenstein IoU | The narrative’s 0.653 is the rounded mean (CSV 0.6527). The median is 0.6705. The nearby 45.4% figure belongs to Belgium. Liechtenstein’s Microsoft-sided agreement is 82.09% in the CSV. |
| Sensitivity totals | The old narrative reports 106,542, 127,764 and 145,116 matches for 3, 5 and 10 m. Each distance/window appears once per area-filter variant. Summing the unfiltered count across all three variants triples the all-window count. Restrict to comparable windows and one row per distance/window to get 34,708, 41,613 and 47,109. |
| QuadKey formatting and summary | The Phase 1 inventory retains leading zeros. The historical CSV import stripped them in downstream key fields and coerced modal keys through floating-point text. The historical global summary reports zero matching keys while direct comparison in `file_stats.csv` yields 948 equal keys and 41 exceptions. The artifacts retain the recorded values. Future Phase 2 and 5 runs preserve key text. |
| Mismatch resolution | Thirty-one rows have one manifest candidate, match the resolved manifest key, and differ from the content mode. Nine ambiguous names resolve to the derived key by size. One Montenegro row records a 0-byte Microsoft partition and an OSM presence check, classified `empty_ms_not_empty_osm`. OSM never supplies replacement Microsoft geometry. |
| Shared keys | 46 recorded keys span multiple Microsoft Location labels. An extent intersection refers to partition bounds. It does not indicate per-building country membership or a duplicate shape. |
| Height samples | The full-corpus count of positive heights is 3,719,414. The Phase 5 recorded sample contains 371,716 positive heights. Use the measured sample count instead of one tenth of the corpus count. |
| Dashboard | The supplied report includes a historical Trust Score, an Accuracy page and Microsoft reference charts. It is a record of the report design. Use the analytical exports and their native labels for TrustPrint’s competition findings. |

The archived response replay reproduced all four Phase 4 exports cell for cell under the repository’s Python environment, including the local 42,588-row pair file. It used the frozen selection, original Microsoft input files for those windows and recorded OSM responses. Live retrieval and full-corpus reruns have different prerequisites.

A separate Phase 5 replay used the archived 5,040,098-row Parquet and historical enriched partition table. Six profile CSVs matched cell for cell. The two tile CSVs and four values in `findings.json` had floating-point differences. Row counts and the published rounded findings agreed.

[Partition inventory](../analysis/file_stats.csv) · [Mismatch audit](../analysis/quadkey_mismatch_resolution.csv) · [Window summary](../analysis/osm_validation_summary.csv) · [Sensitivity](../analysis/osm_sensitivity.csv) · [Findings](key_findings.md)
