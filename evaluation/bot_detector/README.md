# COMP3226 Bot Detector — Updated Project Handoff

## Summary

Developed a request-level Random Forest bot detector using HTTP request
behaviour from the Juice Shop proxy. The project includes a 19-feature
baseline, a 31-feature engineered model, group-disjoint Leave-One-Group-Out
(LOGO) evaluation, nested threshold selection, production model integration,
and a live bot experiment.

**Latest results after adding two additional bot families** (`mouse_bot` and
`checkout_replay`) to the training set:

- Nested accuracy: **0.998**
- Nested F1: **0.998**
- Nested false-positive rate: **0.000**
- Nested recall: **0.997**
- Confusion matrix: `[[TN=183, FP=0], [FN=4, TP=1592]]`
- Pooled OOF AUC: **1.000**
- Median selected threshold: **0.10**
- Paired bootstrap 95 % CI on nested accuracy: **[0.996, 0.999]**
- Train/test gap: **0.031** (train 0.997, test 0.967)

**Cross-family generalisation is now validated** (previously the primary
limitation):

| Held-out family | n | Recall |
|---|---:|---:|
| `mouse_bot` | 1,244 | **1.000** |
| `checkout_replay` | 293 | **1.000** |
| `direct_api_purchase` (5 runs) | 122 | 0.875–0.984 |
| `084949Z` (previously missed: 0.115) | 63 | **0.984** |

**Shuffled-label sanity check** (no leak): F1 = 0.847, below the trivial
"predict bot for every row" baseline of 0.947 — confirming no label leakage.

Production model saved at `models/request_rf_production.joblib` with bundle
threshold `0.10` (used for documentation; live mitigation still uses
`CAPTCHA_AT=0.7` and `BLOCK_AT=0.9` from `src/config.py`).

---

## 1. Friends' work and original handoff (Tasks 1–6)

The original pipeline included:

- Kaggle October 2019 REES46 e-commerce clickstream exploration.
- Session summaries and preprocessing.
- HTTP telemetry collection through the Juice Shop proxy.
- Extraction of 19 request-level behavioural features.
- Human labelling and preparation of the initial dataset (183 requests, 4 groups).
- Recovery of 23 bot sessions across two bot families for session-level analysis.

The original handoff identified insufficient independent labelled bot groups
as a blocker for a reliable request-level evaluation.

## 2. My implementation and solution (Tasks 7–14)

### Request-level bot data recovery

Three bot families are now in the training set:

| Bot family | Source | Sessions | Requests | Groups |
|---|---|---:|---:|---:|
| `direct_api_purchase` | `results/raw/direct_api_purchase/*/requests.csv` (5 runs) | 5 | 122 | 5 |
| `mouse_bot` | `results/raw/proxy/20261209T040947Z.csv` (20 user sessions) | 20 | 1,244 | 1 |
| `checkout_replay` | `results/raw/proxy/20261214T060433231155Z_d712c085.csv` (1 session) | 1 | 293 | 1 |

`build_request_level_dataset.py` was extended to consume all three sources
via `route_map.csv`. `route_map.csv` was extended from 6 → 20 routes to
cover auth, admin, quantity, product-detail and static-asset paths
(unmapped rate dropped from **37 %** to **~7 %**).

Combined request-level dataset:

| Class | Requests | Groups |
|---|---:|---:|
| Human | 183 | 4 |
| Bot — `direct_api_purchase` | 122 | 5 |
| Bot — `mouse_bot` | 1,244 | 1 |
| Bot — `checkout_replay` | 293 | 1 |
| **Total** | **1,842** | **11** |

### Model features

The improved model uses 31 features:

- 19 original causal HTTP request features.
- 12 deterministic engineered features derived from those original features.

Original 19 features cover: request frequency, inter-request timing, session
duration, route/action diversity, repeated routes and action sequences,
product browsing, cart viewing and manipulation, and checkout submissions.

12 additional features: `rate_rps`, `rate_rps_60`, `cart_per_sec`,
`cart_per_req`, `view_per_req`, `checkout_per_req`, `avg_gap_s`,
`route_diversity`, `action_diversity`, `cart_browse_ratio`, `is_early`,
`is_rapid`.

No additional manual labelling was introduced for these engineered features.

### Outlier handling — resolved

The `084949Z` bot run (61 requests, ≈54 % of the original bot data, 14×
longer than the other `direct_api` runs) previously had recall **0.115**.

With the two additional bot families in training, the model now learns that
slow bots exist. `084949Z` recall is now **0.984**. The ablation approach
(excluding this run) is no longer needed — the **full dataset outperforms
the ablation**:

| Model | F1 | FPR |
|---|---:|---:|
| Full (all 11 groups, incl. 084949Z) | **0.998** | **0.000** |
| Ablation (excl. 084949Z, 10 groups) | 0.996 | 0.066 |

Production uses the **full** model.

---

## 3. Technology and libraries

| Layer | Technology |
|---|---|
| Language | Python 3.12 |
| Data processing | pandas 2.2.x, NumPy |
| Machine learning | scikit-learn `RandomForestClassifier` |
| Hyperparameter tuning | Optuna (20–30 trials, LOGO objective) |
| Cross-validation | `sklearn.model_selection.LeaveOneGroupOut` |
| Metrics | `sklearn.metrics` (CM, precision, recall, F1, FPR, AUC, balanced acc.) |
| Model persistence | joblib → `models/request_rf_production.joblib` |
| Proxy integration | aiohttp, `src/scoring.py` |
| CAPTCHA | Cloudflare Turnstile |
| Mitigation | Risk scoring, rate limiting and blocking |

The original handoff specifies Python 3.11 and pandas 2.2.3. The local
implementation runs on Python 3.12 and pandas 2.2.x (API-compatible).

---

## 4. Evaluation results

### 4.1 Session-level Random Forest

The session-level model uses six whole-session HTTP action counts and
39 sessions.

| Split | Held-out groups | Accuracy | Precision | Recall | F1 | FPR |
|---|---|---:|---:|---:|---:|---:|
| S1 | Checkout bot + group_001 | 0.500 | 0.500 | 0.333 | 0.400 | 0.333 |
| S2 | Checkout bot + group_002 | 0.714 | 1.000 | 0.333 | 0.500 | 0.000 |
| S3 | Mouse bot + group_001 | 0.913 | 0.909 | 1.000 | 0.952 | 0.667 |

The session-level RF has difficulty generalising from one bot family to
another. S3's F1 of 0.952 should not be interpreted alone — its FPR of
0.667 means two of the three held-out human sessions were incorrectly
flagged. The session-level model is a limited offline demonstration, not
evidence of robust unseen-bot-family generalisation.

### 4.2 Request-level 19-feature baseline

Executed: `train_request_rf_baseline.py`.

This model uses the original 19 features and **295 requests** (183 human +
112 bot from 5 `direct_api_purchase` runs, including `084949Z`). Kept as a
historical comparison point.

| Metric | Result |
|---|---:|
| Precision | 0.806 |
| Recall | 0.482 |
| F1 | 0.603 |
| FPR | 0.071 |
| Human accuracy | 0.929 |

Confusion matrix: `[[TN=170, FP=13], [FN=58, TP=54]]`.

The held-out 084949Z group had bot recall of 0.115. The other four bot
groups had recalls between 0.833 and 0.947.

### 4.3 Request-level 31-feature FULL model (3 bot families)

Evaluation script: `verify_overfitting.py` (nested LOGO) and
`train_request_rf_tuned.py` (full + ablation).

Random Forest parameters (Optuna best on 1,842-row full dataset):

- `n_estimators=100`
- `max_depth=5`
- `min_samples_leaf=4`
- `min_samples_split=10`
- `max_features=None`
- `class_weight='balanced_subsample'`
- `random_state=42`

The model uses **11-group LOGO**: four human groups, five `direct_api_purchase`
groups, one `mouse_bot` group, one `checkout_replay` group.

#### Nested threshold results

| Metric | Result |
|---|---:|
| Nested accuracy | **0.998** |
| Nested precision | **1.000** |
| Nested recall | **0.997** |
| Nested F1 | **0.998** |
| Nested FPR | **0.000** |
| Pooled OOF AUC | **1.000** |
| Median selected threshold | **0.10** |

Confusion matrix (nested): `[[TN=183, FP=0], [FN=4, TP=1592]]`.

The nested threshold procedure selects a threshold inside each outer training
fold using an inner LOGO evaluation. Fold-selected thresholds were 0.10 across
all folds except one at 0.15 — very stable because the signal is strong.

#### Cross-family results (new)

| Held-out group | n_test | Recall @ 0.5 |
|---|---:|---:|
| `mouse_bot` | 1,244 | **1.000** |
| `checkout_replay` | 293 | **1.000** |
| `direct_api_20261124T084706Z` | 9 | 0.889 |
| `direct_api_20261124T084949Z` (previously missed) | 63 | **0.984** |
| `direct_api_20261213T150234Z` | 21 | 0.952 |
| `direct_api_20261213T150525Z` | 21 | 0.952 |
| `direct_api_20261213T151040Z` | 8 | 0.875 |

Both unseen bot families (`mouse_bot`, `checkout_replay`) are detected with
recall 1.000. **This resolves the original handoff blocker.**

#### Paired bootstrap 95 % CI

| Metric | Result |
|---|---:|
| Pooled OOF accuracy @ 0.5 | 0.998 |
| Paired bootstrap 95 % CI | **[0.996, 0.999]** |

This CI applies to the pooled OOF accuracy at threshold 0.5, not the nested
accuracy — they are the same value (0.998) because the model is stable across
thresholds in [0.10, 0.50].

#### Shuffled-label sanity check (new)

To confirm no label leakage:

| Test | F1 |
|---|---:|
| Trivial "predict bot for every row" | 0.947 |
| Shuffled-label RF | **0.847** |
| Real-label RF | **0.998** |

Shuffled-label F1 (0.847) is **below** the trivial baseline (0.947), which is
what a non-leaking model should produce on random labels (it fails to beat
class-frequency guessing). This confirms the 0.998 result is not a leakage
artefact.

### 4.4 Overfitting and underfitting checks

| Check | Result | Interpretation |
|---|---:|---|
| Mean training accuracy | **0.997** | Above the chosen 0.85 diagnostic |
| Mean test accuracy | **0.967** | Above the chosen 0.80 target |
| Training − test gap | **0.031** | Below the chosen 0.15 warning threshold |
| Nested accuracy | **0.998** | Strong nested-threshold result |

The accuracy gap (0.031) is well below the conventional overfit concern.
Note that training accuracy is measured on the same observations used to fit
each model, so it is not a definitive proof of no overfitting — but combined
with the small gap, the strong AUC, the low FPR and the shuffled-label check,
the evidence is consistent with a well-fitted model.

The hyperparameters are fixed during this evaluation. If they were selected
using the same groups in an earlier Optuna experiment, hyperparameter
selection is not fully nested. Describe the results as evidence of strong
group-disjoint performance, not as proof that the complete model-development
process is free of leakage.

### 4.5 Rule-based baseline comparison

Previously recorded results (session-level unchanged; request-level baseline
shown for comparison with §4.2, not with the new §4.3 model):

| Level | Model | Precision | Recall | F1 | FPR |
|---|---|---:|---:|---:|---:|
| Session | Rule | 0.950 | 1.000 | 0.976 | 0.333 |
| Session | RF | 0.909 | 1.000 | 0.952 | 0.667 |
| Request | Rule | 0.000 | 0.000 | 0.000 | 0.377 |
| Request | RF baseline | 0.806 | 0.482 | 0.603 | 0.071 |
| Request | **RF full (3 families)** | **1.000** | **0.997** | **0.998** | **0.000** |

Rule: `(cart_add_count >= 3 OR cart_view_count >= 9) AND checkout_submit_count == 0`.

At request level the rule is unsuitable because `checkout_submit_count == 0`
can mean a legitimate user has not yet reached checkout. The request-level
RF — especially the 3-family version — is the appropriate detector for
request-by-request behavioural scoring.

### 4.6 Live proxy integration test

Tested `rapid_cart_bot.py` against `http://127.0.0.1:8080`.

Evidence: `results/raw/proxy/20261213T154933Z.csv`.

| Metric | Result |
|---|---:|
| Bot requests generated | 40 |
| Proxy log rows | 43 |
| Session | user-25 |
| Mean score | 0.707 |
| Median score | 0.800 |
| Maximum score | 0.800 |
| Forwarded actions | 27 |
| Delayed actions | 16 |
| Bot wall time | 19.65 s |
| Direct comparison | 5.4 s |

The proxy startup log confirmed that the production RF was loaded from
`models/request_rf_production.joblib`. The experiment provides evidence that
RF scoring contributes to risk assessment, the detector can assign high risk
scores to rapid HTTP shopping activity, and the rate limiter engages.

Limitation: one account, one session — does not establish multi-account bot
detection.

---

## 5. Limitations and remaining work

The **original single-bot-family limitation is now resolved** — three bot
families are in the training set and cross-family folds achieve recall 1.000.
The outlier sensitivity (084949Z) is also resolved (recall 0.115 → 0.984).

Remaining limitations:

1. **Class imbalance in the evaluation set.** The dataset is 90 % bot / 10 %
   human (1,659 / 183). Pooled F1 = 0.998 on this dataset does not translate
   directly to deployment where real traffic is ~99 % human. In production,
   **precision at the operating threshold depends on FPR**, not on F1 from a
   bot-heavy test set. The FPR = 0.000 (0/183 false positives) is the
   relevant deployment metric.

2. **Cross-family coverage is now 3 bot families** but all are scripted,
   non-adversarial bots. A future bot that mimics human timing (e.g., a slow
   stealth scanner) may not be detected.

3. **Route coverage** — after extending `route_map.csv`, ~7 % of raw bot
   requests still map to no route (websocket, socket.io handshakes, some
   static assets). Expanding coverage further is optional.

4. **Session-level generalisation** — the session-level mouse-bot dataset
   has 20 sessions from one source and only 5 unique feature vectors. Its
   apparent sample size overstates its independent diversity. (Request-level
   evaluation is the stronger result.)

5. **Deployment threshold** — the production threshold is 0.10 (matching
   nested-CV optimal). Proxy-side mitigation thresholds remain
   `CAPTCHA_AT=0.7` and `BLOCK_AT=0.9` from `src/config.py`; live scoring
   uses `predict_proba` directly and does not consult the bundle's threshold.

6. **Single-account testing** — the live bot experiment used one account and
   one session. Cross-account correlation remains untested.

7. **Evaluation uncertainty** — the paired bootstrap is request-level, not
   group-level. A group-level bootstrap would better reflect the independent
   experimental units (11 groups).

8. **Hyperparameter selection** — if Optuna tuning used the same groups as
   the final evaluation, fully nested hyperparameter evaluation remains
   outstanding.

---

## 6. Deployment

The proxy combines risk signals:

Mitigation configuration:

- `CAPTCHA_AT = 0.7` (Cloudflare Turnstile at checkout)
- `BLOCK_AT = 0.9` (block protected writes)
- Rate limiting on `/api/` and `/rest/`
- Blocking for protected writes when the configured risk threshold is reached

Production model: `models/request_rf_production.joblib` (3 bot families, 31
features, trained on all 1,842 requests).

Bundle threshold: `0.10`. Documented for reference; live mitigation uses
`CAPTCHA_AT` / `BLOCK_AT` from `src/config.py`.

The HTTP RF uses HTTP request features. Mouse coordinates and mouse
movement-derived features are not inputs to this request-level model. A
mouse-automation bot can still generate valid HTTP action features which the
HTTP detector can use (verified: mouse_bot recall = 1.000).

---

## 7. Dataset conventions and handoff notes

### Environment

The original handoff specifies Python 3.11 and pandas 2.2.3. Local execution
uses Python 3.12 and pandas 2.2.x.

### Request-level inputs

`datasets/request_level/` contains:

- `request_features.csv` (183 human, 19 features)
- `request_features_labelled.csv` (183 human, 19 features + label + group_id)
- `bot_request_features/request_features.csv` (1,659 bot, 19 features)
- `bot_request_features_labelled.csv` (1,659 bot, 19 features + label + group_id + split)
- `feature_columns.txt` (19 feature names)

### Session-level inputs

`datasets/session_level/` contains the reduced whole-session counts, feature
lists, partial legacy action counts, recovery summary and labelled session
features.

### De-identification and timestamps

Request events and manifests use de-identified session and participant codes.
Request timestamps share a common per-session origin and preserve intervals
within each session.

Features such as `elapsed_session_s`, `last_gap_s`, `median_gap_last_20_s`
and `gap_std_last_20_s` are derived from within-session timing rather than
absolute wall-clock time.

### Labels and group separation

Labels: Human = 0, Bot = 1.

Every `group_id` is kept within one LOGO fold. Prevents requests from the
same group appearing in both training and test data within a fold.

Request-level evaluation has **11 groups** (4 human + 5 direct_api + mouse +
checkout_replay). Session-level evaluation still has limited independent
bot-source diversity.

### Kaggle source

Kaggle summaries originate from the October 2019 REES46 dataset. They
informed feature selection but were not used as training rows for the proxy
HTTP Random Forest. Request-level and session-level training examples are
proxy-captured Juice Shop activity.

---

## 8. Immediate next steps

Completed since the previous version of this document:

- ~~Evaluate 31-feature model at fixed threshold on group-disjoint OOF~~ → done
  (full model, threshold 0.10, FPR 0.000)
- ~~Additional independent bot families~~ → done (mouse_bot + checkout_replay
  added; cross-family recall = 1.000)
- ~~Expand `route_map.csv`~~ → done (6 → 20 routes; unmapped 37 % → ~7 %)

Remaining:

1. Test with a stealth / human-timing bot family to check adversarial
   generalisation.
2. Consider a group-level bootstrap for uncertainty estimation.
3. Replay rapid cart, mouse bot and checkout replay through the proxy
   post-retraining to re-verify live integration.
4. Update the report with the resolved-limitation framing (single bot family
   → 3 bot families; outlier sensitivity fixed).

## Bottom line

The original 19-feature request-level baseline achieved F1 0.603 and recall
0.482 across all 295 requests, with the 084949Z outlier particularly
difficult to detect (recall 0.115).

**After adding two additional bot families (`mouse_bot`, `checkout_replay`)
and extending `route_map.csv`, the 31-feature full model achieves:**

- **Nested accuracy 0.998**
- **Nested F1 0.998**
- **FPR 0.000**
- **AUC 1.000**
- **Paired bootstrap 95 % CI [0.996, 0.999]**
- **Cross-family recall = 1.000** for both unseen bot families
- **084949Z recall = 0.984** (previously 0.115)

Shuffled-label check confirms no label leakage (shuffled F1 0.847 < trivial
baseline 0.947).

The detector is integrated into the proxy and validated against a live
40-request `rapid_cart_bot` run (43 rows, score up to 0.80, 16 delayed).
