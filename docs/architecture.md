# Architecture

```mermaid
flowchart TB
    Input["Local source data"] --> Extract["Streaming ingest and geometry checks"]
    Extract --> Scratch["Partition Parquet and hash arrays"]
    Extract --> Merge["Partition inventory and corpus summaries"]
    Scratch --> Merge
    Merge --> Select["Microsoft-side window selection"]
    Select --> Fetch["Overpass retrieval and provenance"]
    Fetch --> Match["Window-level spatial matching"]
    Input --> Match
    Merge --> Profile["Sample profiles and tile flags"]
    Merge --> Handoff["CSV and JSON evidence"]
    Match --> Handoff
    Profile --> Handoff
    Handoff --> Report["Power BI handoff"]
```

The pipeline is a set of batch Python entry points. Phase 1 uses eight workers and streams one partition per worker, emitting bounded per-partition sample and hash files. Phase 2 sorts and reduces the hashes in memory and consolidates the Parquet. Phase 3 is the network-bound OSM stage and records per-window provenance. Phase 4 reads the original Microsoft partition for each window. Phase 5 profiles the consolidated sample and enriched inventory.

The dashboard consumes exported analytical tables. The repository review retained aggregate validation tables and an authentic coverage excerpt. The two local Power BI builds share analytical data, and the handoff documents their legacy report design and the data model proposed for a clean rebuild. [Dashboard handoff](../dashboard/README.md)

## Future work

- Expand the result-blind validation design and prespecify how to report sampling uncertainty.
- Extend ring and multipolygon support, then compare the new algorithm against the original evidence.
- Export a portable, reviewed Power BI project with explicit snapshot identifiers and separate evidence measures.
- Add per-source immutable checksums, automated refresh checks and a published metadata snapshot when licensing permits.
