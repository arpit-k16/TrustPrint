# TrustPrint repository guidance

- Work from the repository root. Install `requirements-dev.txt` and run `python -m pytest` plus `python -m ruff check analysis scripts tests`.
- Treat checked-in analytical exports as historical evidence. Run regeneration in a separate checkout, document any changes, and compare to the recorded snapshot.
- Use synthetic fixtures in offline tests. Keep raw footprint data, OSM responses, credentials, intermediates and unreviewed Power BI binaries out of Git.
- Preserve denominators, units and table grain. OpenStreetMap is an independent reference layer. Report local agreement and keep both field coverage and conditional values visible.
- Maintain the provenance trail when updating methodology, schemas or dashboard handoff.
