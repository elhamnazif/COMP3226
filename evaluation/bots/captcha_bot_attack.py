#!/usr/bin/env python3
"""
COMP3226 - CAPTCHA Bot Attack Test
OWASP Juice Shop 20.3.0

Tests:
1. Checkout without CAPTCHA token.
2. Checkout with invalid CAPTCHA token.
3. Checkout with expired CAPTCHA token.
4. Checkout with reused CAPTCHA token.

A valid token must be obtained from the browser.
Expired and reused tokens must be supplied locally.
"""

import requests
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
        raise RuntimeError(
            "Login response did not contain token or basket ID."
        )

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
            timeout=20
        )

        elapsed = (time.perf_counter() - start) * 1000

        print(f"    HTTP status: {response.status_code}")
        print(f"    Response time: {elapsed:.2f} ms")
        print(f"    Response: {response.text[:300]}")

        passed = response.status_code == 403

        if passed:
            print("    [+] PASS: Checkout attempt was blocked.")
        else:
            print("    [!] CHECK: Unexpected response.")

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
    results = {}

    try:
        print("=" * 65)
        print(" COMP3226 - CAPTCHA BOT ATTACK TEST")
        print("=" * 65)

        health = session.get(
            f"{TARGET_BASE}/api/Products",
            timeout=5
        )
        health.raise_for_status()
        print("[+] Juice Shop is reachable.")

        basket_id = login(session)

        item_id = add_test_product(session, basket_id)

        if item_id is None:
            print("[!] Test stopped because product addition failed.")
            return

        # TEST 1: Missing token
        results["Missing token"] = attempt_checkout(
            session,
            basket_id,
            "Checkout without CAPTCHA token"
        )

        time.sleep(1)

        # TEST 2: Invalid token
        results["Invalid token"] = attempt_checkout(
            session,
            basket_id,
            "Checkout with invalid CAPTCHA token",
            token="invalid-test-token"
        )

        # TEST 3: Expired token
        print("\n" + "-" * 65)
        print("EXPIRED TOKEN TEST")
        print("-" * 65)

        expired_token = getpass(
            "Paste your expired Turnstile token (hidden): "
        ).strip()

        if expired_token:
            results["Expired token"] = attempt_checkout(
                session,
                basket_id,
                "Checkout with expired CAPTCHA token",
                token=expired_token
            )
        else:
            results["Expired token"] = None
            print("[!] Expired token test skipped.")

        # TEST 4: Reused token
        print("\n" + "-" * 65)
        print("REUSED TOKEN TEST")
        print("-" * 65)

        reused_token = getpass(
            "Paste a token that Cloudflare has already verified (hidden): "
        ).strip()

        if reused_token:
            results["Reused token"] = attempt_checkout(
                session,
                basket_id,
                "Checkout with previously used CAPTCHA token",
                token=reused_token
            )
        else:
            results["Reused token"] = None
            print("[!] Reused token test skipped.")

        # SUMMARY
        print("\n" + "=" * 65)
        print(" CAPTCHA TEST SUMMARY")
        print("=" * 65)

        passed = 0
        tested = 0

        for name, result in results.items():
            if result is None:
                status = "NOT TESTED"
            elif result:
                status = "PASS"
                passed += 1
                tested += 1
            else:
                status = "FAIL"
                tested += 1

            print(f"{name:<20}: {status}")

        print("-" * 65)
        print(f"Tests passed: {passed}/{tested}")
        print("=" * 65)

    except requests.exceptions.RequestException as error:
        print(f"[!] Request error: {error}")

    except RuntimeError as error:
        print(f"[!] {error}")

    finally:
        cleanup(session, item_id)
        session.close()


if __name__ == "__main__":
    main()
