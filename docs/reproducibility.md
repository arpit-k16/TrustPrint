# Reproduce TrustPrint

Use a separate checkout or disposable copy so the reference exports remain available for comparison. Run commands from its root with Python 3.14. Phase 1 runs eight workers, Phase 2 needs memory for corpus-scale hash sorting, and raw data, extraction scratch and OSM responses need local storage. Runtime depends on the machine and input snapshot.

```bash
python -m pip install -r requirements-dev.txt
python -m pytest
python -m ruff check analysis scripts tests
```

## Historical inputs

1. Restore the Microsoft archives into `building_footprints_sampled/` and copy [data/sample_manifest.csv](../data/sample_manifest.csv) to `building_footprints_sampled/sample_manifest.csv`. The two supplied archives cover all recorded paths and sizes. The source tree contains a recorded zero-byte Montenegro file and the preserved release reflects that failure. [Data layout](../data/README.md)
2. Run `python scripts/verify_snapshot.py`. Resolve any differences before calling the run a historical replay. If only the published upstream links are available, the same download bytes or local failure may be unavailable. Record a new snapshot if any input differs.
3. To reproduce the OSM-derived outputs exactly, restore the original response JSONs into `analysis/osm_raw/`. The [selection](../analysis/osm_window_selection.csv) and [fetch log](../analysis/osm_fetch_log.csv) provide window, endpoint, query and snapshot provenance. The raw OSM responses are stored locally with the original project.

## Pipeline commands

```bash
python analysis/phase1_extract.py
python analysis/phase2_merge.py
# Phase 3 can be skipped when all original OSM JSONs are restored.
python analysis/phase3_osm_fetch.py --skip-select
python analysis/phase4_osm_match.py
python analysis/phase5_analysis.py
```

With archived OSM responses restored, run Phase 4 directly after Phase 2. Keep the recorded window selection for historical replay. Phase 1 uses unordered worker completion, and Phase 3 uses row order to break ties before its seeded shuffle. Frozen windows preserve the original selection if order or library behavior differs.

Phase 3 resumes successful cached windows based on the log and the existence of their JSONs. Use a clean OSM response directory and fetch log for a fresh run. `--limit N` limits the number of windows considered for troubleshooting. The historical endpoint is the default. Set `TRUSTPRINT_OVERPASS_URL` to use another Overpass-compatible endpoint and `TRUSTPRINT_USER_AGENT` to identify your client. Avoid mixing responses from different runs without recording provenance. Leave failed windows unavailable and review `no_osm_raw` rows.

The mismatch and shared-QuadKey exports also include historical analytical investigation. `python analysis/quadkey_mismatch_integrity.py` annotates integrity on an **existing** mismatch export, using the Phase 1 inventory for canonical names and QuadKeys, plus `dataset-links.csv`, local gzip metadata and optional network evidence. Fresh evidence records the observed count, endpoint and timestamp. The five phases do not reconstruct the original size-resolution or shared-tile investigation end to end. The optional [evidence synthesis](../analysis/evidence_synthesis.py) expects the regenerated match-pair CSV and writes `analysis/evidence_notes.md`.

## Fresh Microsoft sample

Download the current link index from the [Microsoft source page](https://github.com/microsoft/GlobalMLBuildingFootprints) as `dataset-links.csv`, then run:

```bash
python scripts/fetch_all_countries_sampled.py --links-file dataset-links.csv --seed 42 --per-country 5 --estimate-only
python scripts/fetch_all_countries_sampled.py --links-file dataset-links.csv --seed 42 --per-country 5
```

The acquisition utility keeps a single local file per basename within a Location. Review collisions in the newly written manifest before promoting the dataset. After completing Phases 1 and 2, run Phase 3 without `--skip-select` to create new windows, then run Phases 4 and 5. Review the inputs for the separate integrity annotation before invoking it on a fresh run.

## Compare, refresh and roll back

Preserve the input index, sampled manifest, partition inventory, runtime versions, window selection, Overpass provenance and outputs as one snapshot. Start every refresh with clean scratch. Compare row counts, keys, missingness, geometry validity, coverage classes and window metrics to the previous run. Document expected differences from new imagery, reference data, code or reproducibility fixes. Keep an immutable previous input and output bundle so a dashboard refresh can be rolled back by repointing it to that bundle.

Phases 2 and 5 now preserve QuadKey strings. Generated key text and the agreement summary can differ from historical exports. [Known discrepancies](evidence_notes.md)
