# Benchmark results (300 synthetic records)

Direct-ID columns = recall % (higher is better). Unique-match and k<=3 = lower is better.

| Arm | Name | (seen) | (unseen) | Email | Phone | ID | Unique-match % | k<=3 % | Detail kept % | Round-trip % | Latency ms (mean/p95) |
|---|---|---|---|---|---|---|---|---|---|---|---|
| No redaction | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 100.0 | 100.0 | 100.0 | - | 0.0 / 0.0 |
| Stock Presidio | 79.3 | 86.2 | 72.9 | 100.0 | 99.5 | 52.5 | 22.7 | 53.0 | 57.3 | - | 11.9 / 16.9 |
| PrivGate (date shift) | 84.0 | 100.0 | 69.0 | 100.0 | 100.0 | 100.0 | 94.7 | 100.0 | 65.8 | 100.0 | 34.8 / 51.1 |
| PrivGate (month dates) | 84.0 | 100.0 | 69.0 | 100.0 | 100.0 | 100.0 | 8.7 | 31.7 | 52.5 | 100.0 | 32.4 / 44.1 |

## Sample (record 0)
- **No redaction**: Summarise the complaint from Harshita Annamalai, HR manager at the Madurai plant, filed January 18. Contact: harshita.annamalai70@example.in, 67912 14165.
- **Stock Presidio**: Summarise the complaint from <PERSON>, HR manager at the Madurai plant, filed <DATE_TIME>. Contact: <DATE_TIME>.
- **PrivGate (date shift)**: Summarise the complaint from [PERSON_1], [ROLE_1:department manager] at the [SITE_1:manufacturing site], filed January 15. Contact: [EMAIL_1], [PHONE_1].
- **PrivGate (month dates)**: Summarise the complaint from [PERSON_1], [ROLE_1:department manager] at the [SITE_1:manufacturing site], filed [DATE_1:January]. Contact: [EMAIL_1], [PHONE_1].
