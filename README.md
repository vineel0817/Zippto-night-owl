# Zippto Night Owl — Night Delivery Profitability Analysis

End-to-end data analytics and unit-economics profitability project for the **India AI Open, Round 2 — Data Analyst (Build)** competition (**Zippto Night Owl dataset v1.1**).

---

## Project Objective
Zippto launched **Night Owl** (`00:00–04:00 IST` grocery delivery) in Week 9 (**28 September 2026**) across 16 night-enabled dark stores in Bengaluru, Mumbai, Gurugram, and Hyderabad. The objective of this project is to:
1. Clean and audit ~340,000 raw grocery order records across 16 weeks (`2026-08-03` to `2026-11-22 IST`).
2. Answer all **12 competition business questions** using **DuckDB + SQL**, independently cross-verified in **Pandas**.
3. Diagnose why Night Owl orders lose money despite strong customer demand and experiment lift.
4. Deliver an interactive **Streamlit + Plotly** executive dashboard and a board-ready **Final Business Report** (Markdown, CSV, and PDF).

---

## Tools & Tech Stack
- **Language:** Python (`3.13`)
- **Data Cleaning & Validation:** Pandas
- **Analytical Database & Queries:** DuckDB (`2.0.1`) & SQL (`12` standalone `.sql` scripts)
- **Interactive Dashboard & Charts:** Streamlit (`1.69.0`) & Plotly (`7.2.0`)
- **Reporting:** Markdown, CSV (`answer_table.csv`), and print-ready PDF

---

## Folder Structure
```text
zippto folder/
├── app/
│   ├── dashboard.py                         # Streamlit + Plotly dashboard (Cloud entry point)
│   └── data_access.py                       # Read-only DuckDB query layer
├── analysis_results/                        # Saved CSV outputs for Q1–Q12 & 22/22 audit report
├── cleaned_data/                            # Cleaned CSVs (ignored in Git) & cleaning_report.txt
├── data/
│   └── raw/                                 # Untouched v1.1 raw files (ignored in Git)
├── reports/
│   ├── answer_table.csv                     # All 12 questions, verified answers & SQL queries
│   ├── cleaning_report.txt                  # Phase 1 cleaning & validation summary
│   ├── zippto_night_owl_business_report.md  # Full business report (Markdown)
│   └── zippto_night_owl_business_report.pdf # Full business report (11-page PDF)
├── sql/                                     # 12 individual DuckDB SQL files (q01–q12)
├── src/
│   ├── clean_data.py                        # Phase 1 cleaning & validation pipeline
│   ├── run_sql_analysis.py                  # Phase 2 DuckDB loader, runner & Pandas verifier
│   ├── verify_dashboard_metrics.py          # Phase 3 dashboard-vs-Phase-2 validator
│   └── generate_report.py                   # Phase 4A report generator (MD, CSV, PDF)
├── questions.md                             # Official 12 business questions & definitions
├── requirements.txt                         # Pinned Python dependencies
├── zippto.duckdb                            # DuckDB analytical database (42.01 MiB)
├── .gitignore
└── README.md
```

---

## Data-Cleaning Process (`src/clean_data.py`)
All raw files in `data/raw/` remain strictly untouched:
- **Duplicate Investigation & Removal (`3,702` rows):** Removed `1,133` exact full-row duplicates and verified all `2,569` remaining duplicate `order_id` pairs (`2,424` delivered, `81` refunded, `64` cancelled) had **0 conflicting business records** once city spellings and UTC timestamps were normalized.
- **UTC to IST Conversion (`102,224` rows):** Converted all `legacy_pos` / `Z` UTC timestamps to IST (`+05:30`).
- **City Standardization:** Normalized 13 spelling variants (`BLR`, `Bangalore`, `Bombay`, `Gurgaon`, `Hyd`, lowercase/whitespace) into `Bengaluru`, `Mumbai`, `Gurugram`, and `Hyderabad`.
- **Test & Cancelled Order Separation:** Removed `900` deduplicated test orders (`is_test = True`, `C_TEST_QA`) and preserved `8,661` real `CANCELLED` orders separately in `orders_cancelled.csv` (`2.66%` cancellation rate).
- **Parent-Order Refund Linking:** Verified `10,005 / 10,005` refund rows link 1-to-1 to their parent `DELIVERED` order via `base_order_id`, attributing refunds to the **parent order's** Night/Day and post-launch period (correcting for `+6h` refund timestamps affecting `4,303` Night/Day flags and `33` launch-boundary rows).
- **Integrity Validation:** `0` missing `delivered_minutes` or invalid numeric values in `316,981` delivered orders; `0` orphan foreign keys across `customers` (`42,000`), `stores` (`28`), `riders` (`240`), and `experiment_assignment` (`42,000`).

---

## SQL Analysis (`sql/` & `src/run_sql_analysis.py`)
- Built [zippto.duckdb](zippto.duckdb) and wrote 12 modular SQL queries (`sql/q01_delivered_orders.sql` through `sql/q12_experiment_lift.sql`).
- Included all **896 night-enabled store-nights** (`16 stores × 56 nights × ₹2,300`) via explicit `CROSS JOIN` (covering zero-order store-nights) and **all 42,000 assigned users** in the experiment denominator.
- Independently cross-verified every SQL metric in Pandas: **22 / 22 checks passed** (`analysis_results/verification_report.txt`).

---

## Dashboard Features (`app/dashboard.py`)
- **7 Interactive Business Sections:** Executive Overview, Night vs Day Performance, City-wise Net GMV, Contribution Margin Analysis (with unit-economics Waterfall chart & negative-margin red highlighting), Customer Repeat Analysis, Refund Analysis, and Free Delivery Experiment Analysis.
- **Interactive Controls:** Sidebar **City** multiselect and **Night / Day** period focus filter backed by live read-only DuckDB queries (`app/data_access.py`).
- **Indian Currency Formatting:** Proper `₹` grouping and compact `Cr` / `L` KPI display.

---

## Key Business Findings
- **Delivered Orders (16 Weeks):** `316,981` (`173,726` since launch; `16.89%` night share = `29,343` night orders)
- **Net GMV by City (Since Launch):** `#1 Bengaluru` (`₹3,21,23,771.74`), `#2 Mumbai` (`₹2,91,64,027.49`), `#3 Gurugram` (`₹1,70,17,372.66`), `#4 Hyderabad` (`₹1,68,15,852.52`)
- **Operations & Retention:** Night delivers **80.31%** on-time (vs. **66.58%** Day) with an **85.72%** repeat rate (`7,687 / 8,968` night customers), despite smaller baskets (`₹475.08` vs. `₹575.30` AOV) and higher refunds (`2.72%` vs. `1.81%`).
- **Profitability:** Night orders lose **-₹21.52/order** (`-₹6,31,513.43` total) vs. **+₹97.17/order** Day (`+₹1,40,30,313.76`), led by **Hyderabad (`-₹52.14/order`)** and **Gurugram (`-₹50.65/order`)** due to low order density (~23 orders/store-night vs. 45 in Bengaluru).
- **Experiment Insight:** `free_delivery` lifted night orders/user by **+14.86%** (`0.7467` vs. `0.6501`), but waiving the `₹25` delivery fee reduced variable margin per order from `₹61.99` to `₹37.26`.

---

## Setup & Running Locally
1. **Install dependencies:**
   ```bash
   pip install -r requirements.txt
   ```
2. **Launch the Streamlit dashboard:**
   ```bash
   streamlit run app/dashboard.py
   ```
3. *(Optional)* **Re-run validation & pipeline scripts:**
   ```bash
   python src/clean_data.py
   python src/run_sql_analysis.py
   python src/verify_dashboard_metrics.py
   python src/generate_report.py
   ```

---

## Deploying to Streamlit Community Cloud
1. Push this repository to **GitHub using `git push`** (do not use the GitHub browser upload button, because `zippto.duckdb` is `42.01 MiB`, which exceeds the 25 MiB web-upload limit while fitting cleanly under GitHub's 100 MiB `git push` limit).
2. In **Streamlit Community Cloud**, select **New app** and configure:
   - **Main file path:** `app/dashboard.py`
   - **Python version:** `3.13` (matches `requirements.txt`)
3. Deploy — the app connects read-only to `zippto.duckdb` at the repository root and requires no raw or cleaned CSV files at runtime.
