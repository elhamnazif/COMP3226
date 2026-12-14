#!/usr/bin/env python3
"""
COMP3226 - Risk-Based CAPTCHA Trigger Bot
Uses one authenticated account to generate rapid cart activity,
then attempts checkout without a Turnstile token.
"""

import argparse
import requests
import time
import sys

from testbed import add_base_url_argument, register_account

TARGET_BASE = "http://127.0.0.1:8080"
PRODUCT_IDS = [20, 33, 45]
ROUNDS = 5
DELAY = 0.10


def main():
    global TARGET_BASE

    parser = argparse.ArgumentParser(description=__doc__)
    add_base_url_argument(parser)
    args = parser.parse_args()
    TARGET_BASE = args.base_url

    session = requests.Session()

    try:
        print("[1] Checking proxy...")
        r = session.get(f"{TARGET_BASE}/api/Products", timeout=5)
        r.raise_for_status()
        print("[+] Proxy reachable.")

        print("[2] Registering test account...")
        email, password = register_account(
            TARGET_BASE, "captcha-trigger"
        )

        print("[3] Logging in...")
        r = session.post(
            f"{TARGET_BASE}/rest/user/login",
            json={"email": email, "password": password},
            timeout=5
        )
        r.raise_for_status()

        auth = r.json()["authentication"]
        basket_id = auth["bid"]
        token = auth["token"]

        session.headers.update({
            "Authorization": f"Bearer {token}"
        })

        print("[+] Login successful.")
        print(f"[+] Basket ID: {basket_id}")

        print("[4] Generating rapid cart activity...")
        successful = 0
        total = 0

        for round_no in range(1, ROUNDS + 1):
            print(f"\nRound {round_no}")

            for product_id in PRODUCT_IDS:
                try:
                    response = session.post(
                        f"{TARGET_BASE}/api/BasketItems",
                        json={
                            "ProductId": product_id,
                            "BasketId": str(basket_id),
                            "quantity": 1
                        },
                        timeout=5
                    )

                    total += 1

                    if response.status_code in (200, 201):
                        successful += 1

                    print(
                        f"  Add product {product_id}: "
                        f"HTTP {response.status_code}"
                    )

                except requests.RequestException as error:
                    total += 1
                    print(f"  Request error: {error}")

                time.sleep(DELAY)

        print("\n[5] Attempting checkout WITHOUT CAPTCHA token...")

        checkout_start = time.perf_counter()

        response = session.post(
            f"{TARGET_BASE}/rest/basket/{basket_id}/checkout",
            json={},
            timeout=10
        )

        elapsed = (time.perf_counter() - checkout_start) * 1000

        print("\n" + "=" * 60)
        print(" CAPTCHA TRIGGER TEST RESULT")
        print("=" * 60)
        print(f"Account: {email}")
        print(f"Cart requests: {total}")
        print(f"Successful cart requests: {successful}")
        print(f"Checkout HTTP status: {response.status_code}")
        print(f"Checkout response time: {elapsed:.2f} ms")
        print(f"Response: {response.text[:1000]}")

        if response.status_code == 403:
            print("\n[!] Checkout rejected. Check proxy logs to")
            print("    distinguish CAPTCHA-required from other 403s.")
        elif response.status_code == 200:
            print("\n[!] Checkout passed. RF score may have remained")
            print("    below the CAPTCHA threshold.")
        else:
            print("\n[!] Inspect the proxy logs for the decision.")

    except requests.RequestException as error:
        print(f"[!] Request error: {error}")

    except (KeyError, TypeError, ValueError) as error:
        print(f"[!] Unexpected response: {error}")

    finally:
        session.close()


if __name__ == "__main__":
    main()
