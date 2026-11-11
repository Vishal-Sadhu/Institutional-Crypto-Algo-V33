"""Phase 5 — live PAPER vs deterministic replay parity.

The package compares two independently orchestrated pipelines that consume the
same canonical event stream:

* the Phase 4 replay engine (``replay.engine``), and
* the live-style PAPER session adapter (``parity.paper_adapter``).

It classifies every divergence into the roadmap ``DIFF_`` taxonomy, traces the
first divergence backwards through raw -> state -> feature -> score -> gate ->
decision, and emits instrumentation evidence. Nothing here places an order or
changes a production threshold.
"""
