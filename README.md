# DATATRACE: Data Quality & Integrity Analyzer

Schema-independent data quality assessment for CSV and Excel files.

## Run
    python -m venv .venv
    source .venv/bin/activate      # Windows: .venv\Scripts\activate
    pip install -r requirements.txt
    streamlit run app.py

## How it works
Upload → profile → classify (user can override) → universal, semantic and custom checks → score → report.

| Module | Job |
|---|---|
| engine/profiler.py | Loading, data types, patterns |
| engine/classifier.py | Field detection from names and values |
| engine/validator.py | Checks and rule builder logic |
| engine/scoring.py | Quality scores |
| reports/generator.py | Cleaning and exports |

## Scoring
Each dimension is the share of evaluated values that passed. The overall score is the mean of the
applicable dimensions. Unusual numbers are flagged for review but not scored.

## Limits
- Detection is heuristic: check the classifications before relying on results.
- Ambiguous dates follow the per-column day-first or month-first setting.
- Saved corrections are stored in data/corrections.json, shared by everyone using that installation.
- Designed for files that fit in memory; save rules to JSON to reuse them.
- A score reflects only the checks performed, not whether values are true.
