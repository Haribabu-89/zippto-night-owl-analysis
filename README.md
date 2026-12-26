# Zippto Night Owl – Data Analyst Build

## Files
- `reports/Zippto_Night_Owl_Analysis_Report.pdf`: report and one-page CFO memo.
- `sql/answers.sql`: DuckDB SQL for the 12 questions.
- `app.py`: Streamlit dashboard source.
- `data/`: cleaned order exports, experiment summaries and dashboard tables.

## Run dashboard locally
```bash
pip install -r requirements.txt
streamlit run app.py
```

## Publish
Create a public GitHub repository, upload this project, then deploy `app.py` using Streamlit Community Cloud. Set the app's main file to `app.py`. The dashboard must be opened in an incognito browser to verify public access.

## Definitions and decisions
- Night = IST hour 00, 01, 02 or 03.
- Launch boundary = 2026-09-28 00:00 IST.
- One row per `order_id`, preferring `app` where app/legacy copies overlap.
- UTC timestamps ending in `Z` are shifted +330 minutes; naive timestamps are treated as IST.
- Only delivered, non-test orders are included in order metrics. Refund rows are deduplicated and linked to their delivered parent order.
- Net revenue = 22% × (GMV − discount) + delivery fee. Variable contribution = net revenue − rider cost by hour − INR 7 packaging. Night store cost = INR 2,300 × every night-enabled store × every calendar night in the analysis period, including store-nights with no orders.

## Validation warning
The report's answer table is based on the actual mixed-format timestamp parse. Do not replace it with a parser that silently coerces local timestamps to null.
