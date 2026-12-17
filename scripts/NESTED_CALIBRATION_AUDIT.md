# Nested calibration selection audit

This experiment selects one candidate calibrator per market family using an
inner chronological validation window, then measures that choice on a later
outer block. Each calibrator is refit using only data available before the
outer block.

Candidate methods:
- Raw, uncalibrated scoreline distribution
- Joint scoreline temperature scaling
- Macro multiobjective scoreline temperature scaling
- Two-band scoreline temperature scaling

Family winners are reported independently. Their probability matrices are
not merged into an operational output because doing so could violate cross-
market identities. A separate constrained reconciliation experiment is
required before any deployment consideration.

The workflow reads the canonical historical CSV from main in read-only mode.
All scripts and reports remain on edge-v2-development. No production model
or user-facing prediction path is changed.
