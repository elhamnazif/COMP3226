import pandas as pd, os, glob

BASE = r"C:\Users\Lenovo\COMP3226"

# ---------- 1. Master Evidence Table from rq3_evidence_table.csv ----------
print("=" * 80)
print("C1–C6 + S1–S5 MASTER EVIDENCE TABLE  (rq3_evidence_table.csv)")
print("=" * 80)
m = pd.read_csv(os.path.join(BASE, "rq3_evidence_table.csv"))
cols = ["ID", "session", "status", "score", "action",
        "captcha_header_present", "captcha_verified"]
cols = [c for c in cols if c in m.columns]
print(m[cols].to_string(index=False))

# ---------- 2. 2D sweep matrix ----------
print("\n" + "=" * 80)
print("2D SWEEP MATRIX  (sweep_2d_matrix.csv)")
print("=" * 80)
s = pd.read_csv(os.path.join(BASE, "sweep_2d_matrix.csv"))
print(s.to_string(index=False))

# ---------- 3. RQ3 completed/latency table ----------
print("\n" + "=" * 80)
print("RQ3 OUTCOME TABLE (completed)")
print("=" * 80)

# Read latest adaptive CSV if present
adaptive_csv = None
for f in sorted(glob.glob(os.path.join(BASE, "evaluation/results/raw/proxy/*.csv")), key=os.path.getmtime, reverse=True):
    d = pd.read_csv(f)
    if "adaptive_enabled" in d.columns and len(d) and d["adaptive_enabled"].iloc[0] == 1:
        adaptive_csv = f
        break

if adaptive_csv:
    d = pd.read_csv(adaptive_csv)
    n429 = (d["status"] == 429).sum()
    n_fwd = (d["action"] == "forwarded").sum()
    n_rl = (d["action"] == "rate_limited").sum()
    er_min = d["effective_rate"].min() if "effective_rate" in d.columns else "n/a"
    er_max = d["effective_rate"].max() if "effective_rate" in d.columns else "n/a"
    print(f"Adaptive CSV: {os.path.basename(adaptive_csv)}")
    print(f"  forwarded={n_fwd}, rate_limited={n_rl}, 429s={n429}")
    print(f"  effective_rate min/max: {er_min} / {er_max}")
else:
    print("No adaptive CSV found.")

rows = [
    ("Unprotected (C1: SCORING=0, CAPTCHA=0, RATE_LIMIT=0)", "1/1", "40/40", "241 ms"),
    ("Fixed-rate only (RATE_LIMIT=1, CAPTCHA=0, SCORING=1)", "1/1", "37/40 (3 × 429)", "19.65 s total vs 5.4 s direct"),
    ("CAPTCHA-protected, valid token (C5)", "1/1 after solve", "0/1 without token", "421 ms + ~9.8 s solve (lit.)"),
    ("CAPTCHA-protected, missing/invalid (C3/C4)", "0/1", "0/1", "~20 ms (rejected)"),
    ("Adaptive-rate (RL_ADAPTIVE=1, RATE_LIMIT=1, CAPTCHA=0)",
     "1/1 (expected; low-risk score 0.0)",
     "22/30 (8 × 429, exhausted)",
     "4.524 s total; effective_rate 5.0→0.5; tokens min 0.042"),
    ("Adaptive-rate + CAPTCHA (optional combined)", "not tested", "not tested", "not tested"),
]
print(pd.DataFrame(rows, columns=["Condition", "Human completion", "Bot completion", "Latency"]).to_string(index=False))