# How privacy and utility are measured

Everything here is produced by `bench/run_benchmark.py` on a synthetic dataset from `bench/gen_data.py` (300 records, fixed seed). Reproduce it with:

```bash
python bench/gen_data.py
python bench/run_benchmark.py
```

The shift-mode date offset is fixed inside the benchmark, so repeated runs give identical numbers apart from latency.

## Dataset

300 one-sentence requests across HR, healthcare and fintech. Each record contains a person name, a job role, a city plus site type (plant, clinic, branch and so on), and a date. Some also contain an email, phone number, PAN or employee ID. Half of the names come from the gateway's built-in name list and half do not, so recall on unseen names is measured separately. About a third of the roles are not in the role lookup table. Ground truth is stored with each record.

## Arms

1. **No redaction**: the text as written.
2. **Stock Presidio**: Presidio's default recognisers with default entity types, each match replaced by its type name, using the same small spaCy model.
3. **PrivGate, date shift**.
4. **PrivGate, month dates**.

## Metrics

**Direct-identifier recall (higher is better).** For each ground-truth value in each record, the value counts as leaked if it still appears in the text sent out. For names, any name part appearing counts as a leak. Recall is the share not leaked, reported by type.

**Unique-match rate (lower is better).** For each record, take the role, city, site type and date as they appear in the text sent out. Where a value was generalised, the generalised form is used; where it was removed, it is empty. Group the 300 records by that tuple. A record is "unique" if no other record shares its tuple. This is the k = 1 case of k-anonymity, measured within this dataset.

**k <= 3 rate (lower is better).** The share of records whose tuple is shared by at most three records in total.

**Detail kept (a proxy, higher keeps more context).** For each record, role, site and date are scored and averaged, then averaged across records and shown as a percentage. Weights are fixed in the script:

| Part | Score |
|---|---|
| Role as written | 1.0 |
| Role generalised | 0.5 |
| Site and city as written | 1.0 |
| Site type only | 0.5 |
| Date as written | 1.0 |
| Date shifted | 0.8 |
| Month only | 0.4 |
| Anything removed | 0 |

The weights are the team's judgement. This number is not measured answer quality. `bench/utility_llm.py` compares real model answers with a model acting as judge, and needs a Gemini key.

**Round trip.** Restoring the redacted text returns exactly the original text (PrivGate arms only).

**Latency.** Time to redact one request on the machine that ran the benchmark. It excludes provider time and network time.

## Results

See `bench/results.md` for the full table. Summary of the committed run:

| Arm | Names caught | PAN and employee ID caught | Unique-match | Detail kept |
|---|---|---|---|---|
| No redaction | 0% | 0% | 100% | 100% |
| Stock Presidio | 79.3% | 52.5% | 22.7% | 57.3% |
| PrivGate, date shift | 84.0% | 100% | 94.7% | 65.9% |
| PrivGate, month dates | 84.0% | 100% | 8.7% | 52.5% |

What this says:

- A consistent date shift keeps every date distinct, so it barely lowers the unique-match rate within a dataset. Reducing dates to the month does.
- Stock Presidio's low unique-match rate comes partly from masking dates and locations outright, which also removes detail.
- Unseen names are the weakest area (69.0% caught for PrivGate against 72.9% for stock Presidio on the same names).

## Caveats

- The data is synthetic and written by the same team that built the gateway. The role and site vocabularies overlap with the gateway's lookup tables, so the indirect-identifier results are optimistic.
- The unique-match rate describes this dataset. It is not a general measure of privacy and not a proof of anonymity.
- A consistent date shift hides true dates from someone who knows the real date, but that protection is not measured here.
- The whole dataset is processed in one session. Per-request sessions would give different shifted dates for each record.
- Stock Presidio was run with default settings and no tuning.
- Latency numbers depend on the machine.
