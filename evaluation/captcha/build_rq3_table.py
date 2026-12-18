import pandas as pd, glob, os

PROXY_DIR = r"C:\Users\Lenovo\COMP3226\evaluation\results\raw\proxy"

# Known test IDs → CSV filename prefix/substring
TEST_MAP = {
    "C1": "20261215T141623132459Z_95010636",   # 200 forwarded 0.000
    "C2": "20261216T145339256981Z_52a93bc1",   # 200 fwd 0.100 + 403 cr 0.800
    "C3": "20261215T142049214731Z_18b37dd5",   # 403 cr 0.977 (row 1)
    "C4": "20261215T142049214731Z_18b37dd5",   # 403 cf 0.977 (rows 2-3, same file)
    "C5": "20261215T142647244467Z_65e80068",   # 403 cr → 200 cp 0.977
    "C6": "20261216T121512910008Z_a4aee523",   # 400 verified=True → 403 cf verified=False
    "S1": "20261215T122602880268Z_46bcec1a",   # 403 cr 0.977 (threshold 0.05)
    "S2": "20261215T122912145064Z_66ec66f3",   # 403 cr 0.977 (threshold 0.30)
    "S3": "20261215T123131770512Z_8e645e9f",   # 403 cr 0.977 (threshold 0.70)
    "S4": "20261215T123238827025Z_308ef4d9",   # 403 cr 0.977 (threshold 0.90)
    "S5": "20261216T150334604648Z_44cebf95",   # 200 fwd 0.977 (threshold 0.99)
    "D1": "20261217T044122737422Z_d9aff684",   # 0.30, 3 fails — new
    "D2": "20261217T044122737422Z_d9aff684",   # 0.30, 6 fails — same file
    # D3/D4 (0.70) + D5/D6 (0.90) — add when new proxy files created
}

rows = []
other = []

for path in sorted(glob.glob(os.path.join(PROXY_DIR, "*.csv")), key=os.path.getmtime):
    fname = os.path.basename(path)
    try:
        d = pd.read_csv(path)
    except Exception as e:
        print("skip", fname, e)
        continue
    if "path" not in d.columns:
        continue
    co = d[d["path"].str.contains("/checkout", na=False)]
    if co.empty:
        continue
    co = co.copy()
    co["file"] = fname

    # match to test ID
    tid = None
    for k, v in TEST_MAP.items():
        if v in fname or fname.startswith(v):
            tid = k
            break

    if tid:
    	if tid == "C3":  # split C3 and C4 by action
        	rows.append(("C3", co[co["action"] == "captcha_required"]))
        	rows.append(("C4", co[co["action"] == "captcha_failed"]))
    	elif tid == "D1":
        	# both FailLogins 3 and 6 → same file — split by row order
        	rows.append(("D1", co.iloc[:1]))
        	rows.append(("D2", co.iloc[1:]))
    	else:
        	rows.append((tid, co))
    else:
        other.append(co)

print("=" * 110)
print("MAPPED EVIDENCE TABLE (C1-C6, S1-S5)")
print("=" * 110)
all_mapped = []
for tid, co in rows:
    co["ID"] = tid
    all_mapped.append(co)

if all_mapped:
    m = pd.concat(all_mapped, ignore_index=True)
    cols = ["ID", "session", "status", "score", "action",
            "captcha_header_present", "captcha_verified", "ms", "file"]
    cols = [c for c in cols if c in m.columns]
    print(m[cols].sort_values(["ID"]).to_string(index=False))
else:
    print("No mapped files found — check TEST_MAP filenames.")

print("\n" + "=" * 110)
print("OTHER CHECKOUT FILES (e.g. 2D sweep, extra runs)")
print("=" * 110)
if other:
    o = pd.concat(other, ignore_index=True)
    cols = ["session", "status", "score", "action",
            "captcha_header_present", "captcha_verified", "ms", "file"]
    cols = [c for c in cols if c in o.columns]
    print(o[cols].to_string(index=False))
else:
    print("none")

# Save to CSV for pasting into report
out = pd.concat(all_mapped + other, ignore_index=True) if (all_mapped or other) else pd.DataFrame()
if not out.empty:
    out_cols = [c for c in ["ID","session","status","score","action","captcha_header_present","captcha_verified","ms","file"] if c in out.columns]
    out[out_cols].to_csv(r"C:\Users\Lenovo\COMP3226\rq3_evidence_table.csv", index=False)
    print("\nSaved: C:\\Users\\Lenovo\\COMP3226\\rq3_evidence_table.csv")