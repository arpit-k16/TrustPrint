# Contributing

Run `python -m pip install -r requirements-dev.txt`, then `python -m pytest` and `python -m ruff check analysis scripts tests` from the repository root.

Use synthetic test fixtures and label them as such. In proposed analytical changes, identify the dataset snapshot, affected phase, unit and denominator. Explain differences in generated values and attach the before/after comparison. Preserve QuadKeys as text and join by the keys in the [data dictionary](docs/data_dictionary.md).

Review source licenses and provenance before adding data. Report issues with a small reproduction and exclude raw footprints, private local paths and credentials. See the [security policy](SECURITY.md) for sensitive reports.
