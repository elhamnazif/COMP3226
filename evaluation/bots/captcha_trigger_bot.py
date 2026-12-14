#!/usr/bin/env python3
"""COMP3226 - Risk-Based CAPTCHA Trigger Bot"""

import argparse
import requests
import time

from testbed import add_base_url_argument, register_account

PRODUCT_IDS = [20, 33, 45]
DELAY = 0.10


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    add_base_url_argument(parser)
    base = parser.parse_args().base_url

    session = requests.Session()

    try:
        print("[1] Checking proxy...")
        session.get(f"{base}/api/Products", timeout=5).raise_for_status()

        print("[2] Registering account...")
        email, password = register_account(base, "captcha-trigger")

        print("[3] Logging in...")
        r = session.post(
            f"{base}/rest/user/login",
            json={"email": email, "password": password},
            timeout=5
        )
        r.raise_for_status()

        auth = r.json()["authentication"]
        basket_id = auth["bid"]
        session.headers.update({
            "Authorization": f"Bearer {auth['token']}"
        })

        print(f"[+] Logged in. Basket: {basket_id}")

        print("[4] Generating valid cart activity...")
        successful = 0

        # Add each product only once to avoid stock/duplicate errors.
        for product_id in PRODUCT_IDS:
            r = session.post(
                f"{base}/api/BasketItems",
                json={
                    "ProductId": product_id,
                    "BasketId": str(basket_id),
                    "quantity": 1
                },
                timeout=5
            )
            print(f"Product {product_id}: HTTP {r.status_code}")

            if r.status_code not in (200, 201):
                print("[!] Stopping: cart request was unsuccessful.")
                return

            successful += 1
            time.sleep(DELAY)

        print(f"[+] Successful additions: {successful}")

        print("[5] Attempting checkout without CAPTCHA token...")
        r = session.post(
            f"{base}/rest/basket/{basket_id}/checkout",
            json={},
            timeout=10
        )

        print("\n========== CAPTCHA TEST RESULT ==========")
        print(f"Checkout HTTP: {r.status_code}")
        print(f"Response: {r.text[:1000]}")

        if r.status_code == 403:
            print("[!] Check proxy logs for captcha_required or blocked.")
        elif r.status_code == 200:
            print("[!] Checkout passed; CAPTCHA was not triggered.")
        elif r.status_code == 429:
            print("[!] Rate limiter rejected checkout.")

    except requests.RequestException as e:
        print(f"[!] Request error: {e}")

    finally:
        session.close()


if __name__ == "__main__":
    main()
