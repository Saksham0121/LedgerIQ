# GL Intelligence: Build Plan, Learning Path and Market Research

> An MVP plan for an AI-powered General Ledger (GL) and expense anomaly detection platform.
> It is based on the GL Intelligence solution document and on market research done on 2026-11-29.

---

## Table of Contents

1. [What You Are Building (in one paragraph)](#1-what-you-are-building-in-one-paragraph)
2. [Important: Keep It Your Own Project](#2-important-keep-it-your-own-project)
3. [Tech Stack to Study First (Learning Path)](#3-tech-stack-to-study-first-learning-path)
4. [MVP Scope: What's In, What's Out](#4-mvp-scope-whats-in-whats-out)
5. [MVP Architecture](#5-mvp-architecture)
6. [Data Strategy](#6-data-strategy)
7. [Phased Build Plan (Week by Week)](#7-phased-build-plan-week-by-week)
8. [Detection Catalogue](#8-detection-catalogue)
9. [Improvements Over the Original Design](#9-improvements-over-the-original-design)
10. [Market Research](#10-market-research)
11. [Features Ranked by Market Value](#11-features-ranked-by-market-value)
12. [How to Position and Sell It](#12-how-to-position-and-sell-it)
13. [Portfolio and Demo Strategy](#13-portfolio-and-demo-strategy)
14. [Risks and How to Handle Them](#14-risks-and-how-to-handle-them)
15. [Suggested Folder Structure](#15-suggested-folder-structure)
16. [Sources](#16-sources)

---

## 1. What You Are Building (in one paragraph)

A web app where a finance team **uploads its General Ledger and expense data**. The app cleans the data and runs **rules, statistics and ML models** to find suspicious transactions: duplicate payments, wrong GL accounts, split purchases, personal spending and so on. An **LLM explains each finding in plain English** and puts a **dollar value on the exposure**. It can also **turn an auditor's question into a new detection** ("find employees with two hotels on the same night"). Finally, a **dashboard** lets the user investigate the findings and mark each one as confirmed or a false positive.

---

## 2. Important: Keep It Your Own Project

The source document names a real organization (Cognida.ai) and a real client (MTI). If that came from your workplace:

- **Do not reuse client data, client findings or company code.** Build everything from scratch on public or synthetic data.
- **Use a different product name** for your portfolio version, for example "LedgerLens" or "AuditPilot".
- In interviews, describe it as "inspired by the kind of work done in enterprise finance analytics". Do not present it as the company's product.

This protects you legally and makes the project clearly yours.

---

## 3. Tech Stack to Study First (Learning Path)

Study in this order. Each block builds on the previous one. Times assume 2–3 focused hours a day.

### 3.1 Must-know before you start (≈ 3–4 weeks)

| # | Topic | What exactly to learn | Why you need it | Time |
|---|---|---|---|---|
| 1 | **Accounting basics** | Double-entry bookkeeping, debits and credits, Chart of Accounts, journal entries, AP and AR, accruals, reversals, T&E (travel and expense), cost centers, fiscal periods | You can't detect a "wrong GL account" if you don't know what a GL account is. This is the number one thing that separates a toy project from a credible one. | 4–5 days |
| 2 | **Python for data** | pandas, then **Polars** (lazy frames, expressions, `group_by`, joins) | All data cleaning and feature engineering | 5–7 days |
| 3 | **SQL (advanced)** | Window functions (`LAG`, `ROW_NUMBER`, `PARTITION BY`), CTEs, self-joins, `GROUP BY … HAVING` | Most rule-based detections are SQL queries | 5–7 days |
| 4 | **DuckDB + Parquet** | Querying Parquet files with DuckDB, `read_parquet`, DuckDB from Python, columnar storage concepts | Fast analytics on millions of rows on a laptop | 2–3 days |
| 5 | **Statistics for anomalies** | Mean and std vs **median and MAD** (robust stats), z-score, IQR, percentiles, **Benford's Law**, seasonality | The statistical detection layer | 4–5 days |

### 3.2 Core ML and AI (≈ 3 weeks)

| # | Topic | What exactly to learn | Time |
|---|---|---|---|
| 6 | **scikit-learn anomaly detection** | `IsolationForest`, `LocalOutlierFactor`, `KMeans` with distance-to-centroid, `StandardScaler`, one-hot and target encoding for categorical features | 5–6 days |
| 7 | **Evaluating unsupervised models** | Precision@k, recall at a fixed review budget, PR-AUC; why accuracy is useless when only 1% of rows are anomalies | 2 days |
| 8 | **Explainability** | SHAP values (`shap.TreeExplainer` works with Isolation Forest), per-feature contribution | 2 days |
| 9 | **PyTorch basics + Autoencoder** | Tensors, `nn.Module`, training loop, reconstruction error as an anomaly score | 4–5 days (*can be postponed to v2*) |
| 10 | **LLM APIs** | Calling the Claude API (Python SDK), **structured outputs and tool use** (JSON schema), prompt design, token cost, batching, caching | 3–4 days |
| 11 | **Text-to-SQL safety** | Read-only DB connections, SQL parsing and validation with `sqlglot`, allow-listing tables and columns | 1–2 days |

### 3.3 Application layer (≈ 2–3 weeks)

| # | Topic | Use in MVP v1 | Use in v2 (product) |
|---|---|---|---|
| 12 | **Frontend** | **Streamlit** (fastest path to a demo) | **React + TypeScript**, TanStack Table, Recharts or ECharts |
| 13 | **Backend API** | Not needed (Streamlit calls Python directly) | **FastAPI**, Pydantic models |
| 14 | **Database** | DuckDB file only | **PostgreSQL** (users, cases, findings, feedback, audit log) |
| 15 | **Background jobs** | Run inline, show a spinner | **Redis + RQ** (simpler than Celery) |
| 16 | **Containers** | Optional | **Docker + Docker Compose**, then Nginx |
| 17 | **Fuzzy matching** | **RapidFuzz** for merchant and vendor name normalization | Same |
| 18 | **Testing** | pytest for every rule | pytest + CI on GitHub Actions |

### 3.4 Nice-to-have (study only when needed)

- **pgvector or a simple vector store**, for RAG over policy documents (expense policy PDF → "is this allowed?")
- **Time-series anomaly models** (Prophet, STL decomposition), for monthly spend per department
- **Graph analysis** (NetworkX), for links between employees, vendors and bank accounts
- **Anomaly Transformer and other deep sequence models.** Skip these for the MVP. They are hard to justify to finance users and simpler models usually do the job on tabular GL data.

### 3.5 Recommended free resources

- Accounting: *AccountingCoach.com* (debits and credits, chart of accounts), Khan Academy's accounting basics
- Polars: the official Polars user guide
- DuckDB: duckdb.org docs, "DuckDB in Python" section
- Anomaly detection: the scikit-learn "Novelty and Outlier Detection" user guide
- Research reading: *"Detection of Anomalies in Large Scale Accounting Data using Deep Autoencoder Networks"* (Schreyer et al., arXiv 1709.05254). It is the classic paper for exactly this problem.
- Claude API: docs.claude.com (tool use and structured outputs sections)

---

## 4. MVP Scope: What's In, What's Out

The original document describes 7 layers and 4 ML models. **That is a team-year of work.** For an MVP, build a narrow version that works end to end, then widen it.

### In MVP v1 (portfolio-ready)

- [x] Upload CSV or Excel (GL lines + expense claims) → schema mapping → Parquet
- [x] Cleaning: dates, currency, amounts, merchant name normalization
- [x] **10–12 SQL rules** (see [Section 8](#8-detection-catalogue))
- [x] **4 statistical detectors** (robust z-score, round numbers, Benford, frequency spikes)
- [x] **1 ML model**: Isolation Forest, with SHAP explanations
- [x] **Weighted risk score** combining all detectors (not just a union)
- [x] **LLM explanation** for each finding cluster (batched)
- [x] **Natural-language hypothesis → safe SQL → results** (the "wow" feature)
- [x] Dashboard: KPIs, findings table, drill-down, dollar exposure
- [x] Reviewer feedback: Confirm / Dismiss / Needs info on each finding
- [x] Export: PDF or Excel findings report
- [x] **Evaluation page**: precision@k against injected ground-truth anomalies

### Out of MVP (v2 and later)

- Autoencoder, Anomaly Transformer
- Multi-tenant auth, roles, SSO
- Live ERP connectors (NetSuite, QuickBooks, Xero, SAP)
- Receipt image analysis (OCR + AI-generated receipt detection)
- React frontend, FastAPI, Postgres, Redis, Docker (do these as "productionization", like the original document did)

---

## 5. MVP Architecture

```
            ┌──────────────────────────────────────────────────────────────┐
            │                    Streamlit UI (v1)                         │
            │  Upload · Mapping · Dashboard · Findings · Ask-a-Question    │
            └───────────────┬──────────────────────────────┬───────────────┘
                            │                              │
               ┌────────────▼───────────┐       ┌──────────▼───────────┐
               │  1. Ingestion          │       │  6. LLM Layer        │
               │  CSV/XLSX → schema map │       │  - explain findings  │
               │  → Polars clean →      │       │  - NL → SQL (safe)   │
               │  Parquet               │       │  - report summary    │
               └────────────┬───────────┘       └──────────▲───────────┘
                            │                              │
               ┌────────────▼───────────┐                  │
               │  2. Feature Builder    │                  │
               │  per-txn + per-entity  │                  │
               │  features (Polars)     │                  │
               └────────────┬───────────┘                  │
                            │                              │
      ┌─────────────────────┼─────────────────────┐        │
      │                     │                     │        │
┌─────▼──────┐     ┌────────▼───────┐    ┌────────▼─────┐  │
│ 3a. Rules  │     │ 3b. Statistics │    │ 3c. ML       │  │
│ SQL in     │     │ MAD z-score,   │    │ IsolationFor.│  │
│ DuckDB     │     │ Benford, round │    │ + SHAP       │  │
└─────┬──────┘     └────────┬───────┘    └────────┬─────┘  │
      └─────────────────────┼─────────────────────┘        │
                   ┌────────▼────────────┐                 │
                   │ 4. Consolidation    │                 │
                   │ dedupe by txn_id,   │─────────────────┘
                   │ weighted risk score,│
                   │ $ exposure, grouping│
                   └────────┬────────────┘
                   ┌────────▼────────────┐
                   │ 5. Findings store   │  (DuckDB table in v1 → Postgres in v2)
                   │ + reviewer feedback │
                   └─────────────────────┘
```

**Key design choice:** every rule is a **SQL file** with a YAML header (name, description, severity, columns required). LLM-generated hypotheses produce the **same format**. That means one execution engine, one test harness and one cache.

```sql
-- rules/duplicate_payment.sql
-- name: Duplicate vendor payment
-- severity: high
-- requires: [vendor_id, amount, invoice_number, posting_date]
SELECT a.txn_id, b.txn_id AS matched_txn_id, a.amount
FROM gl a JOIN gl b
  ON a.vendor_id = b.vendor_id
 AND a.amount = b.amount
 AND a.txn_id < b.txn_id
 AND abs(date_diff('day', a.posting_date, b.posting_date)) <= 30
WHERE a.amount > 0;
```

---

## 6. Data Strategy

You need data **with known answers** so you can prove your detectors work. Use three sources:

| Source | What it is | Use it for |
|---|---|---|
| **Your own synthetic generator** (Python + Faker) | A fake company with 50 employees, 200 vendors, a COA of about 80 accounts, and 12 months of GL and expense data | **Primary data.** You inject anomalies on purpose (duplicates, wrong GLs, split purchases…) and record them in a `labels` table, which gives you ground truth for precision and recall. |
| **VynFi Journal Entries** (Hugging Face) | About 9.35M synthetic journal-entry lines from a 10-company multinational (a 1M version exists too) | Scale testing: show that DuckDB and Polars handle millions of rows |
| **DIB General Ledger dataset** (used in recent arXiv benchmarks) | A labelled synthetic ledger: 256K posting lines, 102K journal entries | Benchmark your models against published research |

### Minimum schema (canonical model)

```
gl_lines:      txn_id, journal_id, posting_date, posting_time, entity, business_unit,
               department, cost_center, gl_account, gl_account_name, debit, credit,
               amount, currency, vendor_id, vendor_name, description, created_by,
               approved_by, invoice_number, source_system
expenses:      claim_id, employee_id, employee_name, department, expense_date,
               submit_date, merchant_raw, merchant_clean, merchant_category (MCC),
               amount, currency, gl_account, expense_type, city, receipt_present,
               approver_id, mileage_km
vendors:       vendor_id, name, address, bank_account_hash, tax_id, created_date
employees:     employee_id, name, department, manager_id, address, bank_account_hash
coa:           gl_account, name, type (asset/liability/expense…), expected_categories
policy:        rule_key, value   (e.g. hotel_nightly_cap=250, approval_limit=5000)
```

**Tip:** build a **column-mapping screen** so a user can map their CSV headers to this canonical schema. This is what makes the tool work on "any company's data", and it is a strong selling point.

---

## 7. Phased Build Plan (Week by Week)

This assumes you are learning in parallel. Total: **about 10–12 weeks to a strong MVP.**

### Phase 0: Learning sprint (Weeks 1–3)
- Work through [Section 3.1](#31-must-know-before-you-start--34-weeks).
- **Deliverable:** a notebook that loads a CSV into Polars, writes Parquet and runs 3 SQL window-function queries in DuckDB.

### Phase 1: Synthetic data generator (Week 4)
- Build `data_gen/generate.py`: a company, a COA, vendors, employees, 12 months of normal transactions with seasonality.
- Inject 15 anomaly types at a 0.5–2% rate and write them to `labels.parquet`.
- **Done when:** one command produces `gl.parquet`, `expenses.parquet` and `labels.parquet`, and a self-check asserts the label counts.

### Phase 2: Ingestion and cleaning (Week 5)
- CSV/XLSX upload → column mapping → type coercion → date and currency standardization → dedupe of exact duplicate rows (log them, they might *be* the anomaly).
- Merchant normalization: lowercase, strip `*`, store numbers and payment-processor prefixes (`SQ *`, `PAYPAL *`), then RapidFuzz clustering.
- Merchant category: map from MCC if present; otherwise a keyword dictionary, with an LLM fallback for unknowns (cache the results).
- **Done when:** the messy sample file comes out clean, and a data-quality report shows nulls, bad dates and unmapped GLs.

### Phase 3: Rule engine (Week 6)
- SQL-file rule format (see [Section 5](#5-mvp-architecture)), a loader, a runner and a result table.
- Implement 10–12 rules from [Section 8.1](#81-rules-deterministic).
- One pytest per rule using a tiny fixture where you know the answer.
- **Done when:** the rules catch more than 90% of the injected rule-type anomalies.

### Phase 4: Statistics and ML (Weeks 7–8)
- Robust z-score per (GL account, vendor) and per (employee, expense type).
- Benford first-digit test per vendor and per employee, with a chi-square or MAD conformity score. Run it only when n ≥ 100.
- Round-number and just-below-threshold detectors.
- Isolation Forest on engineered features (amount, log amount, deviation from entity median, hour, weekday, days to month-end, vendor age, frequency in the last 30 days, and so on).
- SHAP top-3 features per flagged row → a stored "why".
- **Done when:** the evaluation page shows precision@50 and recall at a 2% review budget for each detector.

### Phase 5: Consolidation and scoring (Week 9)
- Merge all detector outputs on `txn_id`.
- **Risk score** = weighted sum of detector scores × severity × log($ amount). The weights start hand-set and later learn from reviewer feedback.
- **$ exposure** per finding (the duplicate amount, the over-cap amount, the misclassified amount).
- Group findings into **cases** (same employee + same week + same pattern = one case).
- **Done when:** one ranked list of cases, each with detector badges and a $ figure.

### Phase 6: LLM layer (Week 10)
- **Explain:** for each case, send structured facts (never the full raw dataset) and get back JSON: `{title, explanation, why_flagged[], possible_innocent_reasons[], suggested_next_step, confidence}`.
- **Ask-a-question → SQL:** the user types a hypothesis → the LLM gets the schema and sample values and returns SQL with a rule header → it is validated with `sqlglot` (SELECT only, allow-listed tables) → run on a **read-only** DuckDB connection with a row limit → results are shown.
- **Hypothesis suggestions:** the LLM reads the schema and existing rules and suggests 5 new hypotheses to try.
- **Caching:** hash `(prompt template, input facts)` and store the response, so the LLM is never called twice for the same thing.
- **PII masking:** replace employee names with IDs before anything is sent to the LLM.
- **Done when:** an English question like "employees who expensed two hotels on the same night" returns correct rows on the synthetic data.

### Phase 7: Dashboard and reporting (Week 11)
- Pages: **Overview** (total spend, # findings, $ at risk, trend), **Findings** (filter by severity, detector, department or employee), **Case detail** (transactions, explanation, SHAP chart, Confirm/Dismiss buttons), **Ask** (NL query), **Evaluation**, **Rules library**.
- Export a findings report as Excel and PDF.
- **Done when:** a non-technical person can find the top 3 issues in under 2 minutes.

### Phase 8: Productionize and polish (Week 12+)
- Move to **FastAPI + React + Postgres + Redis/RQ + Docker Compose**, mirroring the "productionization" step in the original document.
- README with architecture diagram, GIF demo, evaluation numbers and a "how to run in 1 command" section.
- Deploy a public demo with synthetic data only.

---

## 8. Detection Catalogue

### 8.1 Rules (deterministic)

| # | Rule | Logic (short) | Value to buyer |
|---|---|---|---|
| R1 | Duplicate payment, exact | Same vendor + amount + invoice # | ★★★★★ direct cash recovery |
| R2 | Duplicate payment, fuzzy | Same vendor (fuzzy name) + same amount within ±30 days, invoice # differs only by characters (`INV-001` vs `INV001`) | ★★★★★ |
| R3 | Duplicate expense claim | Same employee + merchant + amount + date | ★★★★ |
| R4 | Two hotels, same night | Same employee, 2+ lodging merchants with overlapping dates | ★★★★ |
| R5 | Split purchase | Same employee or vendor, several transactions on the same day each below the approval limit, together above it | ★★★★★ classic fraud pattern |
| R6 | Just-below-threshold | Amount within 5% below an approval limit | ★★★★ |
| R7 | GL misclassification | Merchant category ≠ expected GL (hotel → "Travel – General" instead of "Lodging") | ★★★★ financial reporting accuracy |
| R8 | Personal or prohibited merchant | Streaming, gym, liquor, gaming, entertainment MCCs | ★★★★ |
| R9 | Weekend or holiday posting | GL entries posted on non-business days or outside 6am–10pm | ★★★ |
| R10 | Unmatched reversal | Negative entry with no matching positive within N days | ★★★ |
| R11 | Mileage over limit | Claimed km > route distance × 1.2, or > daily cap | ★★★ |
| R12 | Vendor = employee | Vendor address or bank hash matches an employee's (ghost vendor) | ★★★★★ high-impact fraud |
| R13 | New vendor, big first payment | Vendor created < 30 days ago, payment > P95 | ★★★★ |
| R14 | Self-approval | `created_by == approved_by` | ★★★★ SOX control failure |
| R15 | Expense submitted long after | `submit_date - expense_date` > 90 days | ★★ |

### 8.2 Statistical

| Detector | Method | Note |
|---|---|---|
| Amount outlier | **Robust z-score** = (x − median) / (1.4826 × MAD) per peer group | Use MAD, not std. A single large outlier inflates the std and hides itself. |
| Frequency spike | Daily or weekly count per entity vs its rolling median | Catches sudden bursts |
| Round numbers | Amount % 100 == 0, or % 1000 == 0, flagged where unusual for that vendor | Invented amounts are often round |
| Benford's Law | First-digit distribution per vendor or employee vs Benford, using a MAD conformity score | Only meaningful with ≥ 100 transactions spanning several orders of magnitude |
| Department spend drift | Month-over-month vs the same month last year, STL residual | Budget-level anomalies |

### 8.3 Machine learning

| Model | When | Features |
|---|---|---|
| **Isolation Forest** (v1) | Default. Fast, works on mixed features, explainable with SHAP | log amount, peer z-score, hour, weekday, day of month, vendor age, txn count in the last 7/30 days, GL-category mismatch flag, user's typical amount |
| **LOF** (v1, optional) | Local density anomalies within peer groups | Same |
| **K-Means distance** (v1, optional) | Behavioral clusters per employee | Aggregated per-employee monthly features |
| **Autoencoder** (v2) | When you have more than 1M rows and want a deep-learning talking point | One-hot GL, vendor and dept + numeric features |
| **Supervised model** (v3) | Once reviewers have labeled a few hundred findings | Train LightGBM on Confirmed vs Dismissed findings. This is the real long-term edge. |

---

## 9. Improvements Over the Original Design

These are upgrades you can build that the original document does not mention. They make your version stronger and are good talking points in interviews.

### 9.1 Detection quality

1. **Weighted risk scoring instead of union consolidation.** A union of all detectors maximizes recall but floods auditors with false positives. Rank by `Σ(weight × score) × severity × $`, and show the detector badges for transparency.
2. **Review-budget metrics.** Auditors can only review about 50–200 items. Report **precision@k** and "$ found in top-k", not just AUC. Recent research on journal-entry testing evaluates detectors in exactly this way, under a review budget.
3. **Feedback loop (human in the loop).** Every Confirm or Dismiss is stored → rule weights adjust → later, a supervised model trains on it. The product gets smarter per customer, and that creates a moat.
4. **Entity-level risk**, not just transaction-level: a risk score per employee, vendor and approver, aggregated over time.
5. **Peer-group baselines.** Compare a sales rep to other sales reps, not to the CFO.
6. **Suppression list.** "This vendor always bills round amounts. Stop flagging it." This cuts alert fatigue.

### 9.2 LLM and AI layer

7. **Generate SQL, not arbitrary Python.** The original document turns LLM pseudocode into "executable logic". That is a security and reliability risk. Restricting the output to validated, read-only SQL is safer and easier to test.
8. **Structured JSON output** for every explanation, so the UI never parses free text.
9. **Show innocent explanations next to each finding** ("possible reasons: conference with two venues"). Auditors trust balanced tools more, and it reduces false accusations.
10. **Policy RAG.** Upload the company's expense policy PDF; the LLM checks findings against the actual policy text and cites the clause.
11. **PII redaction before LLM calls**, plus an option to run a local model for clients that can't send data out.
12. **LLM cost control:** batch similar cases, cache by hash, use a small model (e.g. Claude Haiku 5.5) for narration and a larger one (e.g. Claude Sonnet 5.5) only for hypothesis-to-SQL.

### 9.3 New features with high market demand

13. **AI-generated receipt detection** (v2). AppZen data says AI-made receipts were 70.8% of flagged fraudulent receipts by mid-May 2026, up from 0% in March 2025. Checks: EXIF and metadata, tax math, address versus merchant geodata, duplicate image hashing, and whether the receipt total matches the card transaction.
14. **Ghost-vendor and conflict-of-interest graph.** Link employees, vendors, addresses, bank accounts and phone numbers, then flag shared nodes.
15. **Continuous monitoring mode.** Run nightly on new data and send alerts to Slack or email, instead of a one-off audit.
16. **Recovery tracking.** For confirmed duplicates, track "recovered $" over time. This is the number a CFO cares about most.
17. **SOX and controls evidence pack.** One-click export of the tests run, their results and reviewer sign-off. Audit teams spend a lot of time collecting this evidence by hand.
18. **ERP connectors** (v3): QuickBooks Online, Xero and NetSuite have public APIs. Start with QuickBooks or Xero, since they are easiest to get developer access to.
19. **Audit trail.** Every view, decision and rule change is logged. This is mandatory for selling to auditors.

---

## 10. Market Research

### 10.1 Market size

- **AI in accounting (broad):** about **$9.6B–$10.9B in 2026**, depending on the publisher. Forecasts run to $69B by 2031 (Mordor, 44.6% CAGR) and $121B by 2033 (Persistence, 43.6% CAGR). More conservative estimates put growth at about 26% CAGR (TechSci, GMI).
- **Anomaly detection in accounting software (narrow):** about **$1.15B in 2025** (Intel Market Research), naming MindBridge, SAS, IBM and Wolters Kluwer as key players. That report calls the shift to continuous auditing and real-time monitoring a major opportunity.
- **Adoption is still early.** A Gartner 2025 survey, quoted secondhand, puts finance teams using AI for anomaly or error detection at about 34%. Gartner (Feb 2026) predicts embedded AI in cloud ERP will drive a 30% faster close by 2028, with continuous controls monitoring as one of the benefits.
- **The cost of the problem:** the ACFE's *Occupational Fraud 2026* report says organizations lose about **5% of revenue to fraud each year**. The 2026 global median loss per case is about **$104K**. Asset misappropriation (which includes expense reimbursement fraud) appears in about 90% of cases.
- **Receipt fraud is exploding:** an Emburse survey found that 4 in 10 US employees admitted using AI to create a fake expense receipt.

> Treat market-size numbers as directional. The reports use different definitions and their figures don't line up with each other.

### 10.2 Competitor landscape

| Company | Focus | Target customer | Gap you can exploit |
|---|---|---|---|
| **MindBridge** | AI risk scoring of 100% of GL entries for auditors | Audit firms, large enterprises | Pricing not public (enterprise sales); heavy for small firms |
| **AppZen** | AI audit of T&E expenses, invoices, receipts | Large enterprises | Enterprise pricing; focused on expenses and AP, less on the GL |
| **Oversight** | Spend risk and controls, T&E + AP | Enterprises | Same: enterprise-only |
| **SAP Concur (Verify)** | Receipt verification inside Concur | Concur customers | Only works inside Concur |
| **Ramp / Brex** | Card + expense platforms with AI policy agents | Startups, SMB, mid-market | **Only audit spend on their own cards.** They can't see the GL, AP invoices or other card programs. |
| **Creednz, Trustmi** | Vendor and payment fraud (BEC, bank-detail changes) | Mid-market and enterprise | Payment-security focus, not GL analytics |
| **Rivvun AI** | AI recovery of money lost between contract terms and payment | Fortune 2000 | Contract-centric, enterprise |
| **Celonis** | Process mining | Large enterprises | Expensive, a long implementation |
| **BlackLine, HighRadius** | Close automation, reconciliation, SOX | Mid-market to enterprise | Anomaly detection is a side feature |

### 10.3 Where the gap is (your opportunity)

1. **Mid-market companies ($20M–$500M revenue)** on QuickBooks, Xero, NetSuite or Sage. They are too small for MindBridge or AppZen sales cycles, but they have real leakage, and their finance teams are 3–10 people with no internal audit.
2. **Small and mid-size CPA and audit firms.** They need journal-entry testing for audits but can't justify enterprise tools. A "upload the client's GL → get a risk-ranked JE testing workpaper" tool is directly useful to them.
3. **Cross-system visibility.** Ramp and Brex see only their cards; Concur sees only Concur. A tool that looks at the **whole GL plus all expense sources** fills a real gap.
4. **Explainability.** Finance users distrust black-box scores. Plain-English explanations with innocent alternatives, plus a natural-language query box, are a clear differentiator.

### 10.4 What is in most demand (ranked)

| Rank | Need | Why it sells |
|---|---|---|
| 1 | **Duplicate payment and overpayment detection** | Direct cash back. Easy ROI story: "we found $X in 10 minutes". |
| 2 | **T&E policy violations + AI-fake receipts** | A fast-growing problem in 2025–2026; every company with reimbursements has it |
| 3 | **Journal-entry testing for audits (risk-ranked GL)** | Required work in every financial-statement audit; firms want it faster |
| 4 | **GL misclassification** | Bad classification distorts P&L, budgets and tax. Controllers care about this. |
| 5 | **Vendor fraud (ghost vendors, bank-detail changes)** | High $ per incident; boards care |
| 6 | **Continuous controls monitoring / SOX evidence** | Regulated and public companies must do it; mid-market finds it painful |
| 7 | **Natural-language investigation ("ask your ledger")** | A differentiator and a demo-winner, though rarely the main reason to buy |

---

## 11. Features Ranked by Market Value

Use this to decide what to build first (value ÷ effort).

| Feature | Buyer value | Effort | Build in |
|---|---|---|---|
| Duplicate payment detection (exact + fuzzy) | Very high | Low | **v1** |
| Split purchase / just-below-threshold | High | Low | **v1** |
| GL misclassification (merchant → expected GL) | High | Medium | **v1** |
| Personal / prohibited merchant detection | High | Low | **v1** |
| $ exposure + ranked cases | Very high | Low | **v1** |
| LLM explanations | High | Medium | **v1** |
| NL hypothesis → SQL | Medium (high for demos) | Medium | **v1** |
| Isolation Forest + SHAP | Medium | Medium | **v1** |
| Reviewer feedback loop | High (long term) | Low | **v1** |
| Findings report export (Excel/PDF) | High | Low | **v1** |
| Ghost-vendor / employee–vendor link | Very high | Medium | v2 |
| Policy PDF RAG | Medium | Medium | v2 |
| AI-generated receipt detection | High, trending | High | v2 |
| Continuous monitoring + alerts | High | Medium | v2 |
| QuickBooks/Xero connector | High (removes friction) | Medium | v2 |
| SOX evidence pack | Medium–high | Medium | v3 |
| Supervised model from feedback | High | Medium | v3 |
| Autoencoder / Transformer | Low (buyers don't ask for it) | High | v3, only for a resume talking point |

---

## 12. How to Position and Sell It

### 12.1 One-line pitch

> **"Upload your general ledger and expense data. In 10 minutes, see the duplicate payments, policy violations and misclassified spend you're losing money on, each explained in plain English."**

### 12.2 Ideal first customers

1. **Small and mid-size CPA and audit firms** (they also resell to their clients)
2. **Fractional CFOs and outsourced accounting firms** (one tool, many clients)
3. **Mid-market controllers** at companies with 100–2,000 employees

### 12.3 Business models that fit

| Model | How it works | Why it fits |
|---|---|---|
| **Free scan → paid report** | Upload once, see the $ total for free, pay to see the details | Proves value before asking for money |
| **Contingency or recovery fee** | A % of the duplicate payments actually recovered | This is how traditional recovery-audit firms are often paid; zero risk for the buyer |
| **Per-audit pricing for CPA firms** | A flat fee per client engagement | Matches how audit firms budget |
| **SaaS subscription** | Monthly fee by transaction volume, with continuous monitoring | Recurring revenue once trust is built |

MindBridge, AppZen and Oversight don't publish prices (all are quote-only enterprise sales). **Transparent self-serve pricing is itself a differentiator** for the mid-market.

### 12.4 What buyers will ask, and what you need ready

- **"Is our data safe?"** → PII masking, data deletion after the analysis, an option for local LLMs, a SOC 2 roadmap
- **"How many false positives?"** → the evaluation page with precision@k numbers
- **"Does it work with our ERP?"** → the column-mapping screen now, connectors later
- **"Can our auditors rely on it?"** → audit trail, reproducible rule versions, evidence export
- **"What's the ROI?"** → the "$ found" headline on the dashboard

---

## 13. Portfolio and Demo Strategy

### 13.1 Three-minute demo script

1. Upload a messy synthetic CSV → the mapping screen auto-suggests columns (20s)
2. Data-quality report (15s)
3. Run analysis → **"$84,210 potential exposure across 37 cases"** (20s)
4. Open the top case: a duplicate invoice with a fuzzy-matched vendor name, an LLM explanation and a "next step" (40s)
5. Open a split-purchase case with a SHAP chart (30s)
6. Type *"Show employees who claimed two hotels on the same night"* → generated SQL → results (40s)
7. Evaluation page: "Precision@50 = 0.86 on injected anomalies" (15s)

### 13.2 Resume bullet template

> Built an AI-powered GL anomaly detection platform (Python, Polars, DuckDB, scikit-learn, Claude API, Streamlit, later FastAPI/React/Postgres/Docker). It combines 15 SQL rules, robust statistics and Isolation Forest with SHAP into a weighted risk score, and reaches **X% precision@50** on a 1M-row synthetic ledger. Added an LLM hypothesis-to-SQL engine with read-only validation and cached, PII-masked explanations.

### 13.3 Write-ups that boost credibility

- A blog post: *"Why I used median/MAD instead of z-scores for financial anomalies"*
- A blog post: *"Letting an LLM write SQL against financial data, safely"*
- A GitHub README with the evaluation table and a 1-command Docker run

---

## 14. Risks and How to Handle Them

| Risk | Mitigation |
|---|---|
| Too many false positives → users stop trusting it | Weighted scoring, peer groups, suppression list, feedback loop, precision@k tracking |
| LLM hallucinates a reason | The LLM only receives computed facts and must cite them; the deterministic detectors decide *what* is flagged, the LLM only explains |
| LLM-generated SQL is harmful or wrong | `sqlglot` validation, SELECT-only, allow-listed tables, a read-only connection, a row limit, a time-out, showing the SQL to the user |
| Sensitive financial data sent to third parties | PII masking, aggregate facts only, a local-model option, no real data in the public demo |
| Calling something "fraud" wrongly | Always word it as "potential anomaly / investigation opportunity". Show innocent explanations. A human makes the final call. |
| Scope creep (7 layers, 4 models) | Stick to the [Section 4](#4-mvp-scope-whats-in-whats-out) MVP list. Ship v1 before touching React or Docker. |
| Using employer data or code | Synthetic data only; your own code; a different product name |

---

## 15. Suggested Folder Structure

```
anamoly_detection/
├── GL_Intelligence_Plan.md        ← this file
├── README.md
├── pyproject.toml
├── data_gen/
│   └── generate.py                # synthetic company + injected anomalies + labels
├── data/                          # gitignored: raw/, parquet/, labels/
├── app/
│   ├── ingest/                    # mapping, cleaning, merchant normalization
│   ├── features/                  # feature builder (Polars)
│   ├── detect/
│   │   ├── rules/                 # *.sql rule files with YAML headers
│   │   ├── run_rules.py
│   │   ├── stats.py               # MAD z-score, Benford, round numbers
│   │   └── ml.py                  # Isolation Forest + SHAP
│   ├── consolidate.py             # merge, risk score, $ exposure, cases
│   ├── llm/
│   │   ├── explain.py
│   │   ├── nl_to_sql.py           # + sqlglot validation
│   │   └── cache.py
│   ├── evaluate.py                # precision@k vs labels
│   └── ui/                        # Streamlit pages
└── tests/                         # one test per rule + scoring tests
```

---

## 16. Sources

Market and industry:
- [Mordor Intelligence: AI in Accounting Market](https://www.mordorintelligence.com/industry-reports/artificial-intelligence-in-accounting-market/market-size)
- [Persistence Market Research: AI in Accounting Market 2026–2033](https://www.persistencemarketresearch.com/market-research/ai-in-accounting-market.asp)
- [Technavio: AI in Accounting Market](https://www.technavio.com/report/ai-in-accounting-market-industry-analysis)
- [TechSci Research: AI in Accounting Market](https://www.techsciresearch.com/report/ai-in-accounting-market/24749.html)
- [Global Market Insights: AI for Accounting Market](https://www.gminsights.com/industry-analysis/artificial-intelligence-for-accounting-market)
- [Intel Market Research: Anomaly Detection Accounting Software Market](https://www.intelmarketresearch.com/anomaly-detectionaccounting-software-market-44662)
- [Stealth Agents: AI General Ledger Automation Statistics 2026](https://stealthagents.com/research/ai-general-ledger-automation-statistics-2026)
- [Gartner: Embedded AI in Cloud ERP → 30% Faster Close by 2028 (Feb 2026)](https://gartner.com/en/newsroom/press-releases/2026-02-24-gartner-predicts-embedded-ai-in-cloud-erp-applications-will-drive-a-30-percent-faster-financial-close-by-2028)
- [Gartner Peer Insights: AI-Driven SOX Automation Tools](https://www.gartner.com/reviews/market/ai-driven-sox-automation-tools)
- [BlackLine: CFO's Guide to the Augmented Finance Workforce (cites RSM Middle Market AI Survey 2026)](https://www.blackline.com/resources/your-cfos-guide-to-the-augmented-and-intelligent-finance-workforce/)

Fraud data:
- [ACFE: Occupational Fraud 2026, A Report to the Nations](https://www.acfe.com/report-to-the-nations)
- [Accounting Today: Organizations lose 5% to fraud each year](https://www.accountingtoday.com/news/organizations-lose-5-to-fraud-each-year)
- [Bradyware: 2026 ACFE Fraud Report Insights](https://bradyware.com/2026-acfe-fraud-report-insights/)
- [Accounting Today: Use of AI receipts in expense fraud soars](https://www.accountingtoday.com/news/use-of-ai-receipts-in-expense-fraud-soars)
- [PYMNTS: AI-generated fake receipts now make up 71% of expense fraud](https://www.pymnts.com/?p=3892615)
- [ICAEW: How to spot an AI-generated receipt](https://www.icaew.com/insights/viewpoints-on-the-news/2025/nov-2025/expenses-fraud-how-to-spot-an-ai-generated-receipt)
- [SAP Concur: Fake receipts 2.0](https://www.concur.com/blog/article/fake-receipts-20-why-human-audits-fail-against-ai-and-how-tech-is-fighting-back)

Competitors:
- [G2: AppZen vs MindBridge vs Oversight](https://www.g2.com/compare/appzen-appzen-vs-mindbridge-vs-oversight-oversight)
- [CB Insights: MindBridge competitors](https://www.cbinsights.com/company/mindbridge-ai/alternatives-competitors)
- [rfp.wiki: Error and anomaly detection in finance, AppZen vs MindBridge](https://www.rfp.wiki/accounting-finance/error-and-anomaly-detection-in-finance/appzen-mastermind-platform/mindbridge-platform)
- [Ramp Policy Agent overview](https://support.ramp.com/hc/en-us/articles/44072387128979-Policy-Agent-Overview)
- [Accounting Today: Ramp releases AI agents for expense approvals](https://www.accountingtoday.com/news/ramp-releases-ai-agents-for-expense-approvals-analytics)
- [Brex AI agents](https://www.brex.com/platform/brex-ai)
- [Rivvun AI raises $7.55M for spend recovery](https://thenextweb.com/news/rivvun-ai-seed-enterprise-spend-recovery-icertis)

Datasets and research:
- [Schreyer et al.: Detection of Anomalies in Large Scale Accounting Data using Deep Autoencoder Networks](https://arxiv.org/pdf/1709.05254)
- [Machine learning for journal entry testing under a review budget (arXiv)](https://arxiv.org/pdf/2610.06133)
- [Anomaly Detection in General Ledger Data: Results from a Hybrid Approach (arXiv)](https://arxiv.org/pdf/2609.18228)
- [VynFi Journal Entries 10M (Hugging Face)](https://huggingface.co/datasets/VynFi/vynfi-journal-entries-10m)
- [EY / ASU synthetic accounting data](https://ey-asu-rnd.github.io/SyntheticData)

> Caveats: market-size figures come from paid reports with differing definitions. Competitor accuracy claims (Ramp, Concur and others) are self-reported by the vendors. The ACFE expense-reimbursement percentage should be checked against the full PDF before you quote it. No competitor publishes pricing.
