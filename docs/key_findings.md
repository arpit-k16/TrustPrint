# Key findings

| Scope | Verified observation | Evidence |
| --- | --- | --- |
| Corpus | 50,396,642 records and 989 local partitions, including one zero-byte partition. 225 upstream Location labels. | [Global summary](../analysis/global_summary.json), [partition inventory](../analysis/file_stats.csv) |
| Volume | 4,264,713,992 compressed bytes and 18,398,421,064 counted uncompressed characters reported as bytes in the source schema. | [Global summary](../analysis/global_summary.json) |
| Structure | 0 malformed JSON records, 50,396,642 Polygon rows and 575 invalid geometries. | [Global summary](../analysis/global_summary.json) |
| Duplicates | 0 exact-coordinate duplicates detected by hash. 607 representative-point hash groups and 607 extra records in those groups. | [Duplicate audit](../analysis/duplicate_summary.json) |
| Coverage | 8,513,090 valid confidence values (16.89%) and 3,719,414 positive heights (7.38%). | [Global summary](../analysis/global_summary.json), [partition stats](../analysis/file_stats_enriched.csv) |
| Tile provenance | 41 manifest-versus-modal-content exceptions include 31 genuine disagreements, 9 filename ambiguities resolved toward the derived key and 1 empty local Microsoft partition. 46 QuadKeys span multiple Microsoft Location labels. | [Mismatch audit](../analysis/quadkey_mismatch_resolution.csv), [shared tile audit](../analysis/shared_quadkey_tiles.csv) |
| Morphology | The recorded sample has a 76.012 m² median footprint area. Within-partition confidence-versus-log-area Spearman has median −0.0547 across 139 eligible partitions. | [Findings](../analysis/findings.json), [within-partition table](../analysis/conf_within_tile.csv) |
| Validation coverage | 19 windows selected and fetched. 18 had both layers present, with 7 comparable and 11 sparse. | [Selection](../analysis/osm_window_selection.csv), [fetch log](../analysis/osm_fetch_log.csv), [window results](../analysis/osm_validation_summary.csv) |

## The seven comparable windows

The published window rows sum to **41,613 assigned pairs**, **61,125 Microsoft polygons** and **65,211 OSM polygons**, equivalent to 68.1% Microsoft-sided and 63.8% OSM-sided pooled agreement. The **42,588** assigned pairs across all non-empty windows include the sparse-OSM windows. These totals use different scopes. [Window-level counts](../analysis/osm_validation_summary.csv)

Pooled bucket counts show a larger spread by footprint area than by valid confidence in well-populated buckets. The Microsoft-sided agreement rate was **7.5%** below 10 m² (705 footprints) and **87.7%** in the 100–250 m² bucket (25,606). In the two largest valid-confidence buckets the rates were **55.0%** for 0.8–0.9 (795) and **60.7%** for 0.9–1.0 (21,929). Low-confidence buckets had particularly small denominators. This comparison uses each window’s embedded bucket counts and describes association in the selected sample. [Agreement counts by bucket](../analysis/osm_validation_summary.csv)

At centroid gates of 3 m, 5 m and 10 m the comparable windows yield **34,708**, **41,613** and **47,109** assignments. Applying the 0.5–2.0 area band after assignment leaves **33,293**, **38,141** and **41,004**. These totals select one filter row per window per gate. [Sensitivity export](../analysis/osm_sensitivity.csv)

The [evidence notes](evidence_notes.md) record discrepancies among the historical narrative, detailed exports, and Power BI presentation.
