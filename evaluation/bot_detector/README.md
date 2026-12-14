# COMP3226 Bot Detector — Updated Project Handoff

## Summary

Developed a request-level Random Forest bot detector using HTTP request behaviour from the Juice Shop proxy. The project includes a 19-feature baseline, a 31-feature engineered model, group-disjoint Leave-One-Group-Out (LOGO) evaluation, nested threshold selection, production model integration and a live bot experiment.

The latest nested threshold evaluation reports:

- Nested accuracy: **0.949**
- Nested F1: **0.878**
- Nested false-positive rate: **0.022**
- Confusion matrix: `[[TN=179, FP=4], [FN=8, TP=43]]`
- Median selected threshold: **0.80**

The corrected paired bootstrap reports a 95% confidence interval of **[0.829, 0.915]** for the separate pooled OOF accuracy of 0.872 at threshold 0.5.

These are different evaluation procedures. The nested result uses fold-specific thresholds, while production currently uses a fixed threshold of 0.80. Fixed-threshold production performance still requires separate group-disjoint evaluation.

---

## 1. Friends' work and original handoff (Tasks 1–6)

The original pipeline included:

- Kaggle October 2019 REES46 e-commerce clickstream exploration.
- Session summaries and preprocessing.
- HTTP telemetry collection through the Juice Shop proxy.
- Extraction of 19 request-level behavioural features.
- Human labelling and preparation of the initial dataset.
- Recovery of 23 bot sessions across two bot families for session-level analysis.

The original request-level human dataset contains 183 requests from four groups.

The original handoff identified insufficient independent labelled bot groups as a blocker for a reliable request-level evaluation.

## 2. My implementation and solution (Tasks 7–14)

### Request-level bot data recovery

Discovered five independent `direct_api_purchase` runs already present in:

`results/raw/direct_api_purchase/`

Created `build_request_level_dataset.py` to convert the raw HTTP captures into the existing request-level schema using `route_map.csv`.

Used the existing feature extraction pipeline to generate 112 labelled bot request rows across five group-disjoint groups.

The combined original request-level dataset therefore contains:

| Class | Requests | Groups |
|---|---:|---:|
| Human | 183 | 4 |
| Bot | 112 | 5 |
| Total | 295 | 9 |

### Model features

The improved model uses 31 features:

- 19 original causal HTTP request features.
- 12 deterministic engineered features derived from those original features.

The original 19 features cover:

- Request frequency.
- Time between requests.
- Session duration.
- Route and action diversity.
- Repeated routes and action sequences.
- Product browsing.
- Cart viewing and manipulation.
- Checkout submissions.

The 12 additional features include:

`rate_rps`, `rate_rps_60`, `cart_per_sec`, `cart_per_req`, `view_per_req`, `checkout_per_req`, `avg_gap_s`, `route_diversity`, `action_diversity`, `cart_browse_ratio`, `is_early`, and `is_rapid`.

No additional manual labelling was introduced for these engineered features.

### Outlier handling

The `084949Z` bot run contains 61 requests, approximately 54% of the original bot request dataset, and has substantially different duration characteristics from the other runs.

The full-data experiment retains this run. The ablation production experiment excludes it to assess model performance without its disproportionate influence.

After exclusion:

| Class | Requests |
|---|---:|
| Human | 183 |
| Bot | 51 |
| Total | 234 |

The exclusion is an experimental ablation, not proof that the outlier is invalid bot data.

---

## 3. Technology and libraries

| Layer | Technology |
|---|---|
| Language | Python 3.12 |
| Data processing | pandas 2.2.x, NumPy |
| Machine learning | scikit-learn RandomForestClassifier |
| Hyperparameter tuning | Optuna |
| Cross-validation | LeaveOneGroupOut |
| Metrics | scikit-learn |
| Model persistence | joblib |
| Proxy integration | aiohttp |
| CAPTCHA | Cloudflare Turnstile |
| Mitigation | Risk scoring, rate limiting and blocking |

The original handoff specifies Python 3.11 and pandas 2.2.3. The local implementation was run using Python 3.12 and pandas 2.2.x.

---

## 4. Evaluation results

### 4.1 Session-level Random Forest

The session-level model uses six whole-session HTTP action counts and 39 sessions.

| Split | Held-out groups | Accuracy | Precision | Recall | F1 | FPR |
|---|---|---:|---:|---:|---:|---:|
| S1 | Checkout bot + group_001 | 0.500 | 0.500 | 0.333 | 0.400 | 0.333 |
| S2 | Checkout bot + group_002 | 0.714 | 1.000 | 0.333 | 0.500 | 0.000 |
| S3 | Mouse bot + group_001 | 0.913 | 0.909 | 1.000 | 0.952 | 0.667 |

The session-level RF has difficulty generalising from one bot family to another.

S3's F1 of 0.952 should not be interpreted alone: its FPR of 0.667 means two of the three held-out human sessions were incorrectly flagged.

The session-level model is therefore a limited offline demonstration rather than evidence of robust unseen-bot-family generalisation.

### 4.2 Request-level 19-feature baseline

Executed:

`train_request_rf_baseline.py`

This model uses the original 19 features and all 295 requests, including the 084949Z outlier.

| Metric | Result |
|---|---:|
| Precision | 0.806 |
| Recall | 0.482 |
| F1 | 0.603 |
| FPR | 0.071 |
| Human accuracy | 0.929 |
| Hard-prediction AUC | 0.706 |

Confusion matrix:

`[[TN=170, FP=13], [FN=58, TP=54]]`

The AUC is calculated using hard class predictions, not probability scores, so it should not be presented as conventional probability-based ROC-AUC.

The held-out 084949Z group had bot recall of only 0.115. The other four bot groups had recalls between 0.833 and 0.947.

This baseline demonstrates the difficulty of detecting the outlier bot run using only the original 19 features.

The baseline model is saved separately as:

`models/request_rf.joblib`

### 4.3 Request-level 31-feature ablation model

The improved model uses 31 features and excludes the 084949Z group.

Evaluation script:

`verify_overfitting.py`

Random Forest parameters:

- `n_estimators=200`
- `max_depth=7`
- `min_samples_leaf=5`
- `min_samples_split=2`
- `max_features=None`
- `class_weight='balanced'`
- `random_state=42`

The model uses LOGO with eight groups: four human groups and four remaining bot groups.

#### Nested threshold results

| Metric | Latest result |
|---|---:|
| Nested accuracy | **0.949** |
| Nested precision | 0.915 |
| Nested recall | 0.843 |
| Nested F1 | **0.878** |
| Nested FPR | **0.022** |
| Median selected threshold | 0.800 |

Confusion matrix:

| | Predicted human | Predicted bot |
|---|---:|---:|
| Actual human | 179 | 4 |
| Actual bot | 8 | 43 |

The nested threshold procedure selects a threshold inside each outer training fold using an inner LOGO evaluation. The outer test group is excluded from that threshold-selection process.

The selected fold thresholds were:

`0.80, 0.65, 0.80, 0.80, 0.60, 0.85, 0.70, 0.80`

These are fold-specific thresholds. The nested result is not automatically the performance of the deployed model at a fixed threshold of 0.80.

The fixed-threshold production evaluation remains to be completed.

#### Corrected paired bootstrap

The earlier bootstrap implementation independently sampled the actual labels and predictions, producing an invalid confidence interval.

The calculation was corrected to use the same sampled indices for labels and predictions.

Latest result:

| Metric | Result |
|---|---:|
| Pooled OOF accuracy at threshold 0.5 | 0.872 |
| Paired bootstrap 95% CI | **[0.829, 0.915]** |

Important: this confidence interval applies to the pooled OOF accuracy at threshold 0.5, not the nested accuracy of 0.949.

It is a request-level bootstrap and does not fully account for correlation between requests belonging to the same group. A group-level bootstrap would be preferable for estimating uncertainty across independent groups, although only eight groups are available.

### 4.4 Overfitting and underfitting checks

| Check | Result | Interpretation |
|---|---:|---|
| Mean training accuracy | 0.924 | Above the chosen 0.85 diagnostic |
| Mean test accuracy | 0.878 | Above the chosen 0.80 target |
| Training minus test gap | 0.045 | Below the chosen 0.15 warning threshold |
| Nested accuracy | 0.949 | Promising nested threshold result |

The small accuracy gap is encouraging, but training accuracy is measured on the same observations used to fit each model. It is not a definitive test for overfitting.

Additionally, the hyperparameters are fixed during this evaluation. If they were selected using the same groups in a previous Optuna experiment, hyperparameter selection is not fully nested.

Therefore, describe the results as evidence of promising group-disjoint performance, not proof that the complete model-development process is free of overfitting or leakage.

### 4.5 Rule-based baseline comparison

Previously recorded results:

| Level | Model | Precision | Recall | F1 | FPR |
|---|---|---:|---:|---:|---:|
| Session | Rule | 0.950 | 1.000 | 0.976 | 0.333 |
| Session | RF | 0.909 | 1.000 | 0.952 | 0.667 |
| Request | Rule | 0.000 | 0.000 | 0.000 | 0.377 |
| Request | RF baseline | 0.806 | 0.482 | 0.603 | 0.071 |

Rule:

`(cart_add_count >= 3 OR cart_view_count >= 9) AND checkout_submit_count == 0`

The session-level rule performs better than the session RF in the recorded experiment.

At request level, the rule is unsuitable because `checkout_submit_count == 0` can mean that a legitimate user has not yet reached checkout. This condition can incorrectly flag normal browsing activity.

The request-level RF is the more appropriate approach for request-by-request behavioural scoring.

### 4.6 Live proxy integration test

Tested `rapid_cart_bot.py` against:

`http://127.0.0.1:8080`

Recorded experiment:

`results/raw/proxy/20261213T154933Z.csv`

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
| Bot wall time | 19.65 seconds |
| Direct comparison time | 5.4 seconds |

The proxy startup log confirmed that the production RF was loaded from `models/request_rf_production.joblib`.

The experiment provides evidence that:

- RF scoring contributes to risk assessment.
- The detector can assign high risk scores to rapid HTTP shopping activity.
- Rate limiting was engaged.
- The proxy can apply mitigation to suspicious activity.

The experiment used one account and one session. It does not establish multi-account bot detection or generalisation across different bot families.

---

## 5. Limitations and remaining work

1. **Bot-family generalisation:** All five request-level bot groups originate from the `direct_api_purchase` script family. Independent runs are not equivalent to independent bot families.

2. **Outlier sensitivity:** The 084949Z run remains a difficult detection case. Its exclusion improves the ablation results but should be transparently documented.

3. **Route coverage:** Approximately 37% of raw bot requests were excluded because their routes were not mapped in `route_map.csv`. Expanding route coverage could increase the available training data.

4. **Session-level generalisation:** The session-level mouse-bot dataset has 20 sessions from one source and only five unique feature vectors. Its apparent sample size overstates its independent diversity.

5. **Deployment threshold:** The production threshold is 0.80. Its fixed-threshold group-disjoint performance still needs to be evaluated separately from the fold-specific nested threshold results.

6. **Single-account testing:** The live bot experiment used one account and one session. Cross-account correlation remains untested.

7. **Evaluation uncertainty:** The corrected bootstrap is request-level. Group-level uncertainty estimation would better reflect the independent experimental units.

8. **Hyperparameter selection:** If Optuna tuning used the same groups as the final evaluation, fully nested hyperparameter evaluation remains outstanding.

---

## 6. Deployment

The proxy combines risk signals:

`bot_score = max(rule, rf, telemetry, mouse)`

Mitigation configuration:

- `CAPTCHA_AT = 0.7`
- `BLOCK_AT = 0.9`
- Cloudflare Turnstile at final checkout.
- Rate limiting on `/api/` and `/rest/`.
- Blocking for protected writes when the configured risk threshold is reached.

Production model:

`models/request_rf_production.joblib`

Production threshold:

`0.80`

The HTTP RF uses HTTP request features. Mouse coordinates and mouse movement-derived features are not inputs to this request-level model. A mouse-automation bot can still generate valid HTTP action features, which can be used by the HTTP detector.

---

## 7. Dataset conventions and handoff notes

### Environment

The original handoff specifies Python 3.11 and pandas 2.2.3. The local project was executed with Python 3.12 and pandas 2.2.x.

### Request-level inputs

`datasets/request_level/` contains:

- `request_features.csv`
- `request_features_labelled.csv`
- `bot_request_features_labelled.csv`
- `feature_columns.txt`

The original 19-feature human dataset was combined with the five-run bot dataset.

### Session-level inputs

`datasets/session_level/` contains the reduced whole-session counts, feature lists, partial legacy action counts, recovery summary and labelled session features.

The labelled session table is used for the offline session-level evaluation.

### De-identification and timestamps

Request events and manifests use de-identified session and participant codes.

Request timestamps share a common per-session origin and preserve intervals within each session.

Features such as `elapsed_session_s`, `last_gap_s`, `median_gap_last_20_s` and `gap_std_last_20_s` are derived from within-session timing rather than absolute wall-clock time.

### Labels and group separation

Labels are:

- Human = 0
- Bot = 1

Every `group_id` is kept within one LOGO fold. This prevents requests from the same group from appearing in both training and test data within a fold.

The request-level evaluation has nine groups in the full dataset and eight groups after excluding 084949Z.

The session-level evaluation still has limited independent bot-source diversity.

### Kaggle source

Kaggle summaries originate from the October 2019 REES46 dataset. They informed feature selection but were not used as training rows for the proxy HTTP Random Forest.

The request-level and session-level training examples are proxy-captured Juice Shop activity.

---

## 8. Immediate next steps

1. Evaluate the 31-feature model using the fixed production threshold of 0.80 on the group-disjoint OOF predictions.
2. Compare its accuracy, precision, recall, F1, FPR and confusion matrix against the nested threshold results.
3. Consider group-level bootstrap uncertainty estimation.
4. Evaluate additional independent bot families, including mouse automation, rapid cart and checkout-abandonment bots.
5. Expand `route_map.csv` to recover more useful HTTP request events.
6. Update the final report with separate baseline, ablation, nested-threshold and fixed-production-threshold results.

## Bottom line

The original 19-feature request-level baseline achieved F1 0.603 and recall 0.482 across all 295 requests, with the 084949Z outlier being particularly difficult to detect.

The 31-feature ablation model achieved nested accuracy 0.949, F1 0.878 and FPR 0.022 on 234 requests after excluding that outlier. Its corrected paired bootstrap interval is [0.829, 0.915] for the separate pooled accuracy of 0.872 at threshold 0.5.

The detector has also been integrated into the proxy and exercised against a live 40-request rapid-cart bot run.

The strongest remaining validation task is to measure fixed-threshold performance at 0.80 and test generalisation to independent bot families.
