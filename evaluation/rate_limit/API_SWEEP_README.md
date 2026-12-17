# API Rate Limiting Evaluation

## Experimental design
- Refill rates: 1, 5 and 10 requests/second.
- Burst capacities: 5 and 20 tokens.
- Baseline and rate-limiting-only conditions.
- Normal and burst traffic workloads.
- Five repetitions per experimental condition.
- Total: 120 runs and 13,800 API requests.

## Results
- 100% acceptance of tested normal traffic.
- 70.5–96% rejection of burst traffic.
- No transport or HTTP 5xx errors.
- All request-level evidence audits passed.

## Evidence
evaluation/evidence/rate_limit/api_sweep_20261216T145321441Z.zip

## Limitations
- Three baseline burst runs experienced scheduling anomalies.
- Proxy image IDs differed between campaigns.
- Recorded file hashes were identical across campaigns.
- The supplementary file-integrity audit encountered a
  PowerShell parameter-binding error.

The evaluation demonstrates synthetic API rate-limit enforcement,
not human purchasing fairness or adaptive bot detection.

The original evaluation scripts are preserved as executed.
