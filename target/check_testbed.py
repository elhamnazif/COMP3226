"""Check Juice Shop is ready for a trial."""

import argparse
import json
import sys
import time
import urllib.error
import urllib.request

EXPECTED_VERSION = "20.3.0"
SCARCE_PRODUCT_ID = 42
SCARCE_PRODUCT_STOCK = 1


def get_json(base_url, path, timeout=5):
    with urllib.request.urlopen(base_url + path, timeout=timeout) as resp:
        return json.load(resp)


def wait_until_up(base_url, wait_seconds):
    deadline = time.monotonic() + wait_seconds
    while True:
        try:
            return get_json(base_url, "/rest/admin/application-version")
        except (urllib.error.URLError, ConnectionError, TimeoutError) as error:
            if time.monotonic() >= deadline:
                sys.exit(f"[FAIL] can't reach {base_url}: {error}")
            time.sleep(2)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://127.0.0.1:3000")
    parser.add_argument("--wait", type=int, default=0,
                        help="seconds to keep retrying while Juice Shop starts")
    args = parser.parse_args()
    base = args.base_url.rstrip("/")

    failures = []

    def check(ok, label, detail):
        print(f"[{'OK' if ok else 'FAIL'}] {label}: {detail}")
        if not ok:
            failures.append(label)

    version = wait_until_up(base, args.wait).get("version")
    check(version == EXPECTED_VERSION, "Juice Shop version",
          f"{version} (want {EXPECTED_VERSION})")

    products = get_json(base, "/rest/products/search?q=")["data"]
    check(len(products) > 0, "Products", len(products))

    stock = {q["ProductId"]: q for q in get_json(base, "/api/Quantitys/")["data"]}
    qty = stock.get(SCARCE_PRODUCT_ID, {}).get("quantity")
    check(qty == SCARCE_PRODUCT_STOCK, f"Product {SCARCE_PRODUCT_ID} stock",
          f"{qty} (want {SCARCE_PRODUCT_STOCK}, run target/reset.py)")

    print("Ready." if not failures else f"{len(failures)} check(s) failed.")
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
