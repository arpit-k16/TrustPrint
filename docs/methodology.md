# Analytical methodology

## 1. Extraction and geometry forensics

[Phase 1](../analysis/phase1_extract.py) streams each gzip partition as UTF-8 GeoJSON Lines. The input line count includes malformed lines. JSON must parse to an object. The code audits the property key set, geometry type, ring structure, finite coordinates, and Shapely validity. Invalid shapes may still contribute to the structural audit and sample where the ring computations complete.

- Confidence in `[0, 1]` is valid in the corpus scan. Zero is a valid value, `-1` is the source sentinel, and other negatives, numbers over one, and missing or unreadable values have their own counters.
- Positive height in metres is valid. Zero is counted separately, `-1` is the sentinel, and missing or other negative values have their own counters. Height is left unimputed.
- The per-partition sample uses zero-based input positions with `index % 10 == 0` and successful processing of the exterior ring. Sampling restarts in each partition. A record that fails processing is skipped at its original position.

### Geometry

Coordinates are longitude and latitude in degrees. At representative latitude φ, the local WGS84 scales use semi-major axis `a = 6378137 m`, eccentricity squared `e² = 0.00669437999014`, and `w = sqrt(1 − e² sin² φ)`.

```text
metres per longitude degree = (π / 180) × a × cos(φ) / w
metres per latitude degree  = (π / 180) × a × (1 − e²) / w³
area                         = |Σ (xᵢ yᵢ₊₁ − xᵢ₊₁ yᵢ)| / 2
perimeter                    = Σ hypot(xᵢ₊₁ − xᵢ, yᵢ₊₁ − yᵢ)
compactness                  = 4π × area / perimeter²
```

Partition accumulators use the ring bounding-box midpoint latitude. Sample area, perimeter and compactness use the first exterior ring and its mean latitude. Elongation uses the square root of the larger-to-smaller eigenvalue ratio of the longitude and latitude vertex scatter matrix, with a degenerate sentinel of 999. Closed rings include the duplicated closing vertex in both the vertex count and the vertex mean. The vertex mean is a representative point. Phase 4 uses polygon centroids for matching. Phase 1 metrics omit interior holes.

### Spatial attribution and duplicates

Phase 1 assigns a level-9 Bing QuadKey to the first exterior ring’s vertex mean using the Web Mercator tile calculation, then records the modal derived key and its support per partition. Manifest and derived keys serve distinct provenance purposes. Audit comparisons and size-based disambiguation are described in the [evidence notes](evidence_notes.md).

The duplicate audit uses 64-bit BLAKE2b hashes of compactly serialized coordinate lists and a separate 64-bit mixed hash of representative points rounded to microdegrees. Exact-coordinate matching is sensitive to ring order and coordinate encoding. Point coincidences can come from different polygons.

## 2. Aggregation

[Phase 2](../analysis/phase2_merge.py) combines partition counts, histograms and moments, concatenates Parquet shards, enriches per-partition coverage, and sorts temporary hash arrays to find repeated keys. Coverage uses total records and conditional means divide by the valid-value count. Density uses records per approximate bounding-box km². Treat empty-partition metrics separately from populated partitions.

## 3–4. Independent validation

[Phase 3](../analysis/phase3_osm_fetch.py) selects result-blind windows and acquires OSM. [Phase 4](../analysis/phase4_osm_match.py) builds the reference polygons, measures agreement and reports sensitivity. Thresholds, denominators and data sufficiency are described in the [validation methodology](validation_methodology.md).

## 5. Analytical profiles

[Phase 5](../analysis/phase5_analysis.py) creates 0.5-degree grid aggregates, coverage by area, valid-confidence summaries, within-partition Spearman correlations, tile flags and six morphology clusters. The historical sample profile treats nonnegative confidence as valid. The corpus scan explicitly caps it at one, and the recorded corpus had zero values above one. Positive non-null heights are used for descriptive height-area profiles.

- Within-partition Spearman requires at least 100 sampled nonnegative confidence values. Spearman uses average ranks for tied values.
- The confidence z-score reference uses partitions with more than 100 valid confidence values. Density z-scores use base-10 log density, floored at 0.01 before the log. The anomaly table includes absolute confidence z-scores above 3, density z-scores above 3, or partial confidence coverage from 0.1% to 99.9% inclusive.
- Phase 5 fits six k-means clusters to up to 400,000 sample rows with seed 42. Features are standardized log area, compactness, log elongation and log vertex count. Use the profiles to explore shape distributions. A statistical flag calls for review of its inputs and context.

[Data dictionary](data_dictionary.md) · [Data lineage](data_lineage.md)
