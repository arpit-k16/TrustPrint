# TrustPrint

**From AI-Generated Building Footprints to Trusted Geospatial Intelligence**

![Python 3.14](https://img.shields.io/badge/Python-3.14-3776AB?logo=python&logoColor=white)
![Shapely and GEOS](https://img.shields.io/badge/Spatial%20analysis-Shapely%20%2F%20GEOS-286A5A)
![Power BI](https://img.shields.io/badge/Reporting-Power%20BI-F2C811)
[![MIT code license](https://img.shields.io/badge/Code%20license-MIT-176B57)](LICENSE)

TrustPrint is an evidence-driven geospatial data-quality command centre. It makes it possible to audit **50.4 million** Microsoft ML building footprint records from file ingestion through dashboard handoff, with separate indicators for geometry, field coverage, spatial provenance, and agreement with OpenStreetMap.

**Microsoft Innovate 2026 at Bennett University · Problem Statement #35 · From Messy CSV to Trusted Dashboard**

The source partitions have a `.csv.gz` suffix and contain GeoJSON Lines. A clean parse says little about field availability, geometry validity, or which tile a footprint belongs to. TrustPrint surfaces each of those questions independently so analysts can decide which data to use for a given task.

## Results at a glance

| Check | Recorded result | Evidence |
| --- | --- | --- |
| Corpus | 50,396,642 records in 989 local partitions under 225 Microsoft Location labels | [Global summary](analysis/global_summary.json) |
| Volume | 4.26 GB compressed and about 18.4 GB of counted decompressed content | [Partition inventory](analysis/file_stats.csv) |
| Structural quality | 0 malformed JSON records and 575 invalid geometries | [Global summary](analysis/global_summary.json) |
| Duplicates | 0 exact coordinate-list duplicate geometries and 607 representative-point hash coincidences | [Duplicate audit](analysis/duplicate_summary.json) |
| Coverage | 16.89% valid confidence and 7.38% positive height | [Global summary](analysis/global_summary.json) |
| Tile provenance | 41 manifest/content mismatches, including 31 confirmed disagreements. 46 manifest QuadKeys appear under multiple Location labels. | [Mismatch audit](analysis/quadkey_mismatch_resolution.csv), [shared QuadKeys](analysis/shared_quadkey_tiles.csv) |
| Cross-layer comparison | 19 selected windows, including 18 with both layers present. Of those 18, 7 were comparable and 11 were sparse in OSM. | [Validation summary](analysis/osm_validation_summary.csv) |

Within the seven comparable windows, match rates varied more across well-populated footprint-size buckets than across well-populated valid-confidence buckets. The comparison is descriptive and conditioned on window selection and OSM coverage. [Key findings](docs/key_findings.md)

## Pipeline

```mermaid
flowchart LR
    MS["Microsoft manifest and gzip partitions"] --> P1["1 · Stream, audit and sample"]
    P1 --> P2["2 · Aggregate and check duplicates"]
    P2 --> P3["3 · Select windows and fetch OSM"]
    OSM["OpenStreetMap via Overpass"] --> P3
    P3 --> P4["4 · Match and test sensitivity"]
    MS --> P4
    P2 --> P5["5 · Profile coverage, shape and tiles"]
    P2 --> OUT["Analytical evidence and Power BI handoff"]
    P4 --> OUT
    P5 --> OUT
```

- **Extract and aggregate** · Stream JSON records from gzip, audit numeric sentinels and geometry validity, and sample every tenth input record per partition. Compute exterior-ring area and perimeter in a local WGS84 metric approximation, plus compactness, elongation and a vertex-mean representative point. [Methodology](docs/methodology.md)
- **Audit spatial provenance** · Compare the manifest QuadKey with the modal level-9 key derived from representative points. Record duplicated basenames, shared QuadKeys and the Montenegro download failure. Microsoft Location is an upstream label and does not verify per-building country. [Evidence notes](docs/evidence_notes.md)
- **Compare independent layers** · Select windows using Microsoft-side density and confidence before looking at OSM. Assemble and clean OSM polygons, use a centroid STRtree to find nearby candidates, and assign one-to-one matches in descending IoU order. Test centroid-distance gates and area-ratio filters. [Validation methodology](docs/validation_methodology.md)
- **Profile and hand off** · Deliver partition coverage, local correlations, density and confidence flags, shape clusters and a spatial grid. Coverage uses all eligible records as its denominator. Confidence means and quantiles condition on valid values. Height stays a coverage and descriptive metric without imputation. [Data dictionary](docs/data_dictionary.md)

## Power BI handoff

![Two cards from the original Power BI export showing valid confidence and height coverage](dashboard/screenshots/coverage.png)

*Confidence and height panels cropped from the original Power BI export. The exact values and definitions are in the [global summary](analysis/global_summary.json).*

The two supplied Power BI builds use the same analytical data. This repository includes the audited CSV handoff, one genuine export excerpt, and the model inventory and rebuild notes. The local builds include legacy scoring and accuracy labels, some of which need revision before they can serve as the competition dashboard. Power BI report binaries remain local. [Dashboard status and model](dashboard/README.md)

## Quick start

Use **Python 3.14** from the repository root. The tests run offline after dependency installation.

```bash
python -m venv .venv
# Linux or macOS
source .venv/bin/activate
# Windows PowerShell uses .venv\Scripts\Activate.ps1 instead
python -m pip install -r requirements-dev.txt
python -m pytest
python -m ruff check analysis scripts tests
```

Start with the [findings](docs/key_findings.md) or open the evidence files under `analysis/`. To reproduce the five phases, prepare the Microsoft partition tree and manifest, run the two extraction phases, restore or fetch OSM for the selected windows, run matching, then run the final analysis. The [reproduction guide](docs/reproducibility.md) lists commands, inputs, output paths, snapshot verification and refresh steps.

| Path | Contents |
| --- | --- |
| [analysis/](analysis/) | Five phases, the QuadKey resolver, evidence generator and checked-in exports |
| [scripts/](scripts/) | Acquisition utilities and local snapshot verification |
| [data/](data/) | Historical input manifest and data acquisition guide |
| [dashboard/](dashboard/) | Power BI handoff notes and authentic coverage excerpt |
| [docs/](docs/) | Architecture, lineage, methodology, dictionary and evidence |
| [tests/](tests/) | Synthetic pipeline tests and checks on the published evidence |

Python, NumPy and pandas handle parsing and aggregation. PyArrow writes Parquet, Shapely/GEOS supplies geometry operations and spatial indexing, Requests handles data retrieval, and Power BI is the reporting layer.

## Interpretation and uses

OpenStreetMap is an independent reference layer. Agreement describes spatial matching under explicit rules. An unmatched footprint has unknown status, and the seven comparable windows cover a small, selected sample. Microsoft’s published benchmarks describe separate evaluation data. [Scientific limitations](docs/limitations.md)

Potential uses include triaging data refreshes, reviewing tile provenance before regional reporting, and checking field coverage before using footprint attributes for planning or exposure analysis. Future work includes a larger prespecified validation design, better multipolygon and hole handling, and a portable Power BI project with evidence-based measures. [Architecture and scope](docs/architecture.md)

## Credits and reuse

TrustPrint is a StatGenius competition project. Thanks to Microsoft for publishing the source footprints and to **© OpenStreetMap contributors** for the independent reference layer. The project is independently developed.

Original TrustPrint code and documentation are MIT-licensed. Microsoft data is under CDLA Permissive 2.0, and the OSM source database is under ODbL 1.0. Cite the project using the provided metadata and retain the applicable source attributions. [License](LICENSE) · [Notices](NOTICE.md) · [Citation](CITATION.cff) · [Contributing](CONTRIBUTING.md)

## Contributors

- [Arpit Kumar](https://github.com/arpit-k16)
- [Lakshay Bansal](https://github.com/LakshayBansal06)
- [Yash Bansal](https://github.com/YashBansal26)
