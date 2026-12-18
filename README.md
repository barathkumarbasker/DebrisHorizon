# DebrisHorizon

**Mapping and Mitigating Orbital Hazards Beyond the Horizon**

An offline-first conjunction screening radar built for **NAYASA HackFest '26**. It propagates orbital catalogs using SGP4, scores close-approach candidates against configurable miss-distance thresholds, and renders an interactive SVG dashboard with client-side filtering and CSV/JSON export.

## Architecture

- **Snapshot & Propagation (`fetch_snapshot.py`, `propagator.py`):** Fetches/pins orbital element snapshots and runs SGP4 propagation across a screening horizon to produce raw conjunction candidates and step-error metrics.
- **Scoring & Thresholding (`scorer.py`):** Dependency-free utility for re-processing raw snapshot JSON, applying risk tiers, and generating summary statistics.
- **Static Dashboard (`dashboard/index.html`):** Zero-dependency HTML/CSS/JS radar featuring KPI cards, a risk-tier breakdown bar, live threshold sliders, asset/category/search filters, linear/log distance scaling, an event inspector, snapshot upload, and filtered CSV/JSON export.
- **Pinned Offline Data (`outputs/demo_24h.json`):** Default snapshot loaded by the dashboard so demos remain deterministic without live network calls.

## Used APIs & Modules

- **CelesTrak GP Data (TLE):** Public two-line element orbital catalog snapshots.
- **`sgp4`:** Simplified General Perturbations 4 orbital propagator.
- **Python Standard Library:** `http.server` (local static hosting) and JSON/CSV processing utilities.

## Quick Start (Local Server)

Run from the **project root** so `dashboard/index.html` can `fetch("../outputs/demo_24h.json")` cleanly:

```bash
# 1. (Optional) Refresh/generate a snapshot & run scoring
python fetch_snapshot.py
python propagator.py
python scorer.py

# 2. Serve the project locally (zero external web dependencies)
python -m http.server 8000