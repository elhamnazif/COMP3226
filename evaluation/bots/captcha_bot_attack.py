#!/usr/bin/env python3
"""
COMP3226 - CAPTCHA Bot Attack Test
Tests whether the proxy blocks checkout attempts
with missing and invalid Turnstile tokens.
"""

import requests
import sys
import time
from getpass import getpass

TARGET_BASE = "http://127.0.0.1:8080"
PRODUCT_ID = 20


def login(session):
    print("\nEnter your local Juice Shop test account.")
    email = input("Email: ").strip()
    password = getpass("Password: ")

    response = session.post(
        f"{TARGET_BASE}/rest/user/login",
        json={"email": email, "password": password},
        timeout=10
    )

    response.raise_for_status()

    auth = response.json().get("authentication", {})
    token = auth.get("token")
    basket_id = auth.get("bid")

    if not token or basket_id is None:
        raise RuntimeError("Login response did not contain token or basket ID.")

    session.headers.update({
        "Authorization": f"Bearer {token}"
    })

    print("[+] Login successful.")
    print(f"[+] Basket ID: {basket_id}")

    return basket_id


def add_test_product(session, basket_id):
    print("\n[*] Adding a test product to the basket...")

    response = session.post(
        f"{TARGET_BASE}/api/BasketItems",
        json={
            "ProductId": PRODUCT_ID,
            "BasketId": str(basket_id),
            "quantity": 1
        },
        timeout=10
    )

    print(f"    Add product status: {response.status_code}")

    if response.status_code not in (200, 201):
        print("[!] Could not add test product.")
        print(response.text[:500])
        return None

    try:
        item_id = response.json()["data"]["id"]
    except (ValueError, KeyError, TypeError):
        print("[!] Could not obtain basket item ID.")
        return None

    print(f"[+] Test product added. Basket item ID: {item_id}")
    return item_id


def attempt_checkout(session, basket_id, test_name, token=None):
    print(f"\n[*] Test: {test_name}")

    headers = {}

    if token is not None:
        headers["X-Turnstile-Token"] = token

    start = time.perf_counter()

    try:
        response = session.post(
            f"{TARGET_BASE}/rest/basket/{basket_id}/checkout",
            headers=headers,
            timeout=15
        )

        elapsed = (time.perf_counter() - start) * 1000

        print(f"    HTTP status: {response.status_code}")
        print(f"    Response time: {elapsed:.2f} ms")
        print(f"    Response: {response.text[:500]}")

        passed = response.status_code == 403

        if passed:
            print("    [+] PASS: Checkout attempt was blocked.")
        else:
            print("    [!] CHECK: Unexpected response. Investigate this result.")

        return passed

    except requests.exceptions.RequestException as error:
        print(f"    [!] Request failed: {error}")
        return False


def cleanup(session, item_id):
    if item_id is None:
        return

    print("\n[*] Removing test product...")

    try:
        response = session.delete(
            f"{TARGET_BASE}/api/BasketItems/{item_id}",
            timeout=10
        )

        print(f"    Cleanup status: {response.status_code}")

    except requests.exceptions.RequestException as error:
        print(f"[!] Cleanup failed: {error}")
        print("[!] Check your basket manually.")


def main():
    session = requests.Session()
    item_id = None

    try:
        print("=" * 60)
        print(" CAPTCHA BOT ATTACK TEST")
        print("=" * 60)

        health = session.get(
            f"{TARGET_BASE}/api/Products",
            timeout=5
        )
        health.raise_for_status()
        print("[+] Juice Shop is reachable.")

        basket_id = login(session)

        item_id = add_test_product(session, basket_id)

        if item_id is None:
            print("[!] Test stopped because the product could not be added.")
            return

        time.sleep(1)

        results = []

        # Test 1: No CAPTCHA token.
        results.append(
            attempt_checkout(
                session,
                basket_id,
                "Checkout without CAPTCHA token"
            )
        )

        time.sleep(1)

        # Test 2: Fake CAPTCHA token.
        results.append(
            attempt_checkout(
                session,
                basket_id,
                "Checkout with invalid CAPTCHA token",
                token="invalid-test-token"
            )
        )

        print("\n" + "=" * 60)
        print(" TEST SUMMARY")
        print("=" * 60)
        print(f"Missing token blocked: {'PASS' if results[0] else 'FAIL'}")
        print(f"Invalid token blocked: {'PASS' if results[1] else 'FAIL'}")
        print(f"Tests passed: {sum(results)}/{len(results)}")

    except requests.exceptions.RequestException as error:
        print(f"[!] Request error: {error}")

    except RuntimeError as error:
        print(f"[!] {error}")

    finally:
        cleanup(session, item_id)
        session.close()


if __name__ == "__main__":
    main()
