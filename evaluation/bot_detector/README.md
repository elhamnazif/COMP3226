# COMP3226 bot detector handoff

Use Python 3.11 and `pandas==2.2.3` for this standalone data pipeline.

- `datasets/request_level/` contains the 19-feature request table and its labelled copy. Use the accompanying `feature_columns.txt` to select model inputs.
- `datasets/session_level/` contains the reduced, whole-session counts, its input feature list, partial legacy action counts and a recovery summary. Use the labelled session table for an offline demo.
- The request events and manifest use de-identified session and participant codes. Request timestamps have a common per-session origin and preserve intervals within each session.
- Labels are human `0` and bot `1` in feature tables. Keep each `group_id` in a single split. A valid three-way evaluation is pending sufficient independent labelled groups in both classes.
- The Kaggle summaries come from the October 2019 file of the [REES46 dataset](https://www.kaggle.com/datasets/mkechinov/ecommerce-behavior-data-from-multi-category-store).
