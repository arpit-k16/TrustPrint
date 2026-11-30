# Data acquisition and local layout

[sample_manifest.csv](sample_manifest.csv) records 998 upstream link selections under 225 Location labels. Nine pairs of links converge on the same Location and basename in the historical downloader layout. The corpus inventory has 989 local paths, including the recorded zero-byte Montenegro file. Keep the manifest’s row order for historical verification. The last link supplies the Phase 1 manifest label for an ambiguous basename. See the separate mismatch audit for the size-based resolution. [Evidence notes](../docs/evidence_notes.md) · [CDLA Permissive 2.0](CDLA-Permissive-2.0.txt)

| Path | Purpose |
| --- | --- |
| `data/sample_manifest.csv` | Historical link metadata and acquisition choices |
| `building_footprints_sampled/<Location>/<filename>.csv.gz` | Local Microsoft gzip partitions containing newline-delimited GeoJSON |
| `building_footprints_sampled/sample_manifest.csv` | Manifest consumed by Phase 1 |
| `dataset-links.csv` | Local full upstream index for optional acquisition and QuadKey integrity checks |
| `analysis/osm_raw/<window_id>.json` | Local Overpass responses for historical or newly fetched windows |
| `analysis/tmp/` and `analysis/buildings_sample.parquet` | Local extraction intermediates and sampled features |
| `analysis/*.csv` and `analysis/*.json` | Reviewed analytical snapshot and destinations for newly generated results |

For the original run, use the historical archives if you have them. They were checked against all 989 recorded paths and compressed sizes, including two Argentina files absent from the loose source tree. Install the manifest under the input directory and verify the files before processing. Compressed size proves inventory consistency and cannot authenticate byte-for-byte identity.

For a fresh sample, obtain `dataset-links.csv` via the current Microsoft source page and use the existing downloader with that index. It selects up to five rows per Location with seed 42 by default. Use `--estimate-only` to preview the selection without downloading partitions. A current index produces a new snapshot. [Microsoft index and source](https://github.com/microsoft/GlobalMLBuildingFootprints)

The round-one downloader and the targeted 15-Location and OSM utilities remain in [scripts/](../scripts/) for reference. The reproduction guide uses the all-Location sampler and the five-phase window workflow.

The repository excludes raw source partitions, private workspace state, archives, building-level samples, raw OSM responses, match-pair rows and temporary hashes. The test suite builds a small synthetic GeoJSON fixture at runtime. Included analytical tables are the recorded project data. [Reproduction commands](../docs/reproducibility.md) · [Licensing and attribution](../NOTICE.md)
