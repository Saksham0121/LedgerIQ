# Benchmarks

## VynFi Journal Entries, 1M version (2026-12-08)

[VynFi/vynfi-journal-entries-1m](https://huggingface.co/datasets/VynFi/vynfi-journal-entries-1m) (Apache-2.0): synthetic journal-entry lines from a multinational group, with VynFi's own anomaly and fraud flags. Despite the name, the three training shards hold **667,584 lines**.

Run with:

```bash
docker compose run --rm --no-deps -v "$PWD/data/vynfi":/vynfi:ro worker python -m app.benchmarks.vynfi /vynfi
```

`app/benchmarks/vynfi.py` maps the VynFi columns to the canonical schema (as a user would on the mapping screen) and casts everything to text, the way a CSV export arrives. It then runs the same cleaning and enrichment code as an upload, followed by the real analysis job. VynFi's `is_anomaly` / `is_fraud` lines become the labels.

**Machine:** Apple silicon (aarch64), Docker VM with 10 CPUs and 8 GB RAM, production `ledgeriq-api` image.

| Stage | Time | Peak memory (process RSS) |
|---|---|---|
| Map, clean, enrich, write Parquet | 2.9 s | 1.8 GB |
| Analysis job (all five steps) | 14.1 s | 1.9 GB |
| — rules (15 + R5_claims; the expense rules are skipped, the data has no claims) | 3.4 s | |
| — statistics | 0.8 s | |
| — machine learning (Isolation Forest + SHAP on the top 1%) | 6.5 s | |
| — consolidation (91,265 raw findings → 87,737 findings → 12,202 cases) | 3.0 s | |
| — evaluation | 0.3 s | |

661,803 lines remain after cleaning, and 169,635 of them are labelled anomalous: a quarter of the ledger, far denser than a real one.

### Detection quality against VynFi's labels

| Ranking | Flagged | Precision | precision@50 | precision@100 | precision@200 | Labelled $ in the top 100 |
|---|---|---|---|---|---|---|
| Weighted risk score | 87,737 | 0.28 | 0.40 | 0.38 | 0.40 | $403.4M |
| Plain union (most detectors first) | 87,737 | 0.28 | 0.80 | 0.82 | 0.88 | $29.2M |

| Detector | Flagged | Precision |
|---|---|---|
| R10 reversal with no original | 69,744 | 0.21 |
| R9 weekend, holiday or out of hours | 16,093 | 0.60 |
| isolation_forest | 3,524 | 0.87 |
| R6 just below the approval limit | 1,829 | 0.22 |
| peer_z | 75 | 0.32 |

**On the demo company the weighted ranking wins clearly** (precision@100 of 1.00 against 0.56). **Here it does not**, and the reason is clear:

- **R10 is built for a ledger where expense accounts are only credited by reversals.** In VynFi, as in many real ledgers, credits to expense accounts are routine (reclassifications, accrual releases), so R10 fires on 70k lines. Its large amounts and 0.8 weight then push them to the top of the weighted ranking. Weighted still finds 14x more labelled dollars in its top 100, but mostly through R10's big credits.
- **Isolation Forest is the most precise detector on this data (0.87)** but starts at weight 0.4, so its findings rank below R10's.
- The union happens to win because lines where several detectors agree (usually Isolation Forest with R9) rank first.

Next steps this points to: R10 should look only at entries that reverse something (same document type or reference), and detector weights should come from reviewer feedback rather than staying hand-set. The plan already includes the feedback loop.

Not measured: a cold start on a slower disk, and the API's upload and mapping round trip for a file this size (the CSV would be about 150 MB, under the 200 MB upload limit).
