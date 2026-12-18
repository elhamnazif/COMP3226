import pandas as pd, glob, os

THRESHOLDS = {
    "20261217T044122737422Z_d9aff684": 0.30,   # D1, D2, B3(0.12 fwd), B4(0.788 req)
    "20261217T045216035654Z_a67b3d39": 0.05,   # B1(0.12 req), B2(0.79 req)
    "20261215T122602880268Z_46bcec1a": 0.05,   # S1
    "20261215T122912145064Z_66ec66f3": 0.30,   # S2
    "20261215T123131770512Z_8e645e9f": 0.70,   # S3
    "20261215T123238827025Z_308ef4d9": 0.90,   # S4
    "20261216T150334604648Z_44cebf95": 0.99,   # S5
    "20261216T145339256981Z_52a93bc1": 0.70,   # C2, C2b
}

rows = []
for f in glob.glob("evaluation/results/raw/proxy/*.csv"):
    stem = os.path.basename(f).replace(".csv", "")
    if stem not in THRESHOLDS:
        continue
    d = pd.read_csv(f)
    co = d[d["path"].str.contains("/checkout", na=False)]
    for _, r in co.iterrows():
        if r["action"] not in ("captcha_required", "captcha_failed",
                               "captcha_passed", "forwarded"):
            continue
        rows.append({
            "score": round(float(r["score"]), 3),
            "thresh": THRESHOLDS[stem],
            "status": int(r["status"]),
            "action": r["action"],
            "file": stem[:25],
        })

df = pd.DataFrame(rows).sort_values(["thresh", "score"]).drop_duplicates(
    subset=["score", "thresh", "action"])

print("=== DETAILED ROWS (sorted by threshold, then score) ===")
print(df[["thresh", "score", "status", "action", "file"]].to_string(index=False))

# Short labels for matrix
def short(a):
    return {"captcha_required": "req", "captcha_failed": "fail",
            "captcha_passed": "pass", "forwarded": "fwd"}[a]

df["cell"] = df["status"].astype(str) + " " + df["action"].map(short)

print("\n=== 2D MATRIX (rows=score, cols=CAPTCHA_AT) ===")
piv = df.pivot_table(index="score", columns="thresh", values="cell",
                     aggfunc=lambda x: " / ".join(sorted(set(x))))
print(piv.fillna("—").to_string())

print("\n=== STATUS-ONLY MATRIX (200 vs 403) ===")
df["stat"] = df["status"].astype(str)
piv2 = df.pivot_table(index="score", columns="thresh", values="stat",
                      aggfunc=lambda x: "/".join(sorted(set(x))))
print(piv2.fillna("—").to_string())

# Save for the report
df.to_csv(r"C:\Users\Lenovo\COMP3226\sweep_2d_matrix.csv", index=False)
print("\nSaved: C:\\Users\\Lenovo\\COMP3226\\sweep_2d_matrix.csv")