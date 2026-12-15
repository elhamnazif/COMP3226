"""
COMP3226 Juice Shop CAPTCHA checkout demo (Playwright).

Automates:
1. Register a fresh local test account and log in.
2. Add exactly two different products.
3. Create and select a dummy delivery address.
4. Select a delivery method.
5. Create and select a dummy test payment card.
6. Click "Place your order and pay". The proxy answers 403 and shows the
   CAPTCHA, which the script does not try to solve.

Install:
    python -m pip install playwright
    python -m playwright install chromium

Run from your COMP3226 project root:
    python .\\evaluation\\bots\\captcha_playwright_demo.py --base-url http://127.0.0.1:8080

Optional:
    --hold 60       Keep the browser open for 60 seconds at the end.
    --headless      Run Chromium without a visible window.
"""

import argparse
import re
import subprocess
import sys
from datetime import datetime
from pathlib import Path

from playwright.sync_api import (
    TimeoutError as PlaywrightTimeoutError,
    sync_playwright,
)


def log(message):
    print(message, flush=True)


def fail(message):
    raise RuntimeError(message)


def wait(page, milliseconds=700):
    page.wait_for_timeout(milliseconds)


def screenshot(page, label):
    safe = re.sub(r"[^a-zA-Z0-9_-]+", "-", label).strip("-").lower()
    filename = f"captcha-demo-{safe}.png"
    try:
        page.screenshot(path=filename, full_page=True)
        log(f"[Screenshot] {filename}")
    except Exception as exc:
        log(f"[Screenshot warning] {exc}")
    log(f"[URL] {page.url}")


def dismiss_overlays(page):
    """Dismiss Juice Shop welcome and cookie-consent overlays."""
    candidates = [
        page.get_by_role("button", name=re.compile(r"^\s*Dismiss\s*$", re.I)),
        page.get_by_role("button", name=re.compile(r"Me want it!?|Accept all|Accept", re.I)),
        page.get_by_text("Me want it!", exact=True),
        page.get_by_text("Dismiss", exact=True),
    ]
    for locator in candidates:
        try:
            button = locator.first
            if button.is_visible(timeout=500):
                button.click(timeout=2000)
                wait(page, 350)
        except Exception:
            pass


def _visible_text(locator):
    try:
        return re.sub(r"\s+", " ", locator.inner_text()).strip()
    except Exception:
        return ""


def choose_expiry_dropdown(page, field_label, preferred_values, fallback_index):
    """
    Select the expiry month/year from the actual controls in this Juice Shop
    payment form. The diagnostic run confirmed that these are native HTML
    <select> elements, not mat-select controls.
    """
    native_selects = page.locator("select:visible")

    # First try the accessible label. This already works for Expiry Month.
    try:
        labelled = page.get_by_label(re.compile(re.escape(field_label), re.I)).first
        if labelled.count() and labelled.is_visible(timeout=500):
            if labelled.evaluate("(el) => el.tagName.toLowerCase()") == "select":
                options = labelled.locator("option")
                available = []
                for i in range(options.count()):
                    opt = options.nth(i)
                    value = opt.get_attribute("value")
                    label = _visible_text(opt)
                    if value and label and not opt.is_disabled():
                        available.append((value, label))
                for preferred in preferred_values:
                    for value, label in available:
                        if preferred.casefold() in (value.casefold(), label.casefold()):
                            labelled.select_option(value=value)
                            selected = labelled.input_value()
                            if selected == value:
                                log(f"[OK] Selected {field_label}: {label} (value={value})")
                                return label
    except Exception:
        pass

    # The diagnostic output confirmed the payment page has two native selects:
    # index 0 = month, index 1 = year. Use that stable order as a fallback.
    if native_selects.count() > fallback_index:
        select = native_selects.nth(fallback_index)
        options = select.locator("option")
        available = []
        for i in range(options.count()):
            opt = options.nth(i)
            value = opt.get_attribute("value")
            label = _visible_text(opt)
            if value and label and not opt.is_disabled():
                available.append((value, label))

        # Prefer an explicitly requested option when it exists.
        for preferred in preferred_values:
            for value, label in available:
                if preferred.casefold() == value.casefold() or preferred.casefold() == label.casefold():
                    select.select_option(value=value)
                    selected = select.input_value()
                    if selected == value:
                        log(f"[OK] Selected {field_label}: {label} (value={value})")
                        return label

        # The diagnostic output showed the year select's first offered value
        # is 2080, not 2030. Select the first real enabled year option exposed
        # by the application instead of hard-coding a year the page does not offer.
        if "year" in field_label.lower():
            year_options = []
            for value, label in available:
                match = re.search(r"\b(20\d{2})\b", value) or re.search(r"\b(20\d{2})\b", label)
                if match:
                    year_options.append((int(match.group(1)), value, label))
            if year_options:
                # Choose the earliest year actually offered by the application.
                _, value, label = min(year_options, key=lambda item: item[0])
                select.select_option(value=value)
                selected = select.input_value()
                if selected == value:
                    log(f"[OK] Selected {field_label}: {label} (value={value}; first available year)")
                    return label

        # For month, choose 12 if available, otherwise stop rather than guessing.
        if "month" in field_label.lower():
            for value, label in available:
                if value == "12" or label.casefold() in {"12", "december"}:
                    select.select_option(value=value)
                    if select.input_value() == value:
                        log(f"[OK] Selected {field_label}: {label} (value={value})")
                        return label

        log(f"[DIAGNOSTIC] {field_label} options: {available}")
    else:
        log(
            f"[DIAGNOSTIC] Expected native select #{fallback_index + 1} "
            f"for {field_label}; found {native_selects.count()} visible selects."
        )

    screenshot(page, f"{field_label}-selection-failed")
    fail(f"Could not select {field_label} from the available native HTML options.")


def first_visible(locators, timeout=2500):
    for locator in locators:
        try:
            candidate = locator.first
            candidate.wait_for(state="visible", timeout=timeout)
            return candidate
        except Exception:
            continue
    return None


def click_one(page, locators, description, required=True):
    locator = first_visible(locators)
    if locator is None:
        if required:
            screenshot(page, f"missing-{description}")
            fail(f"Could not find a visible control for: {description}")
        return False
    locator.click()
    log(f"[OK] Clicked {description}")
    return True


def fill_first(page, selectors, value, description, required=True):
    locator = first_visible([page.locator(selector) for selector in selectors])
    if locator is None:
        if required:
            screenshot(page, f"missing-{description}")
            fail(f"Could not find the field: {description}")
        log(f"[SKIP] Optional field not found: {description}")
        return False
    locator.fill(value)
    log(f"[OK] Filled {description}")
    return True


def fill_by_hint(page, hints, value, description, required=True):
    """
    Locate a field using its label, placeholder, aria-label, name, or id.
    Uses exact-ish field hints and checks visibility before filling.
    """
    for hint in hints:
        try:
            loc = page.get_by_label(re.compile(re.escape(hint), re.I)).first
            if loc.is_visible(timeout=500):
                loc.fill(value)
                log(f"[OK] Filled {description}")
                return True
        except Exception:
            pass

        selectors = [
            f'input[placeholder*="{hint}" i]',
            f'textarea[placeholder*="{hint}" i]',
            f'input[aria-label*="{hint}" i]',
            f'textarea[aria-label*="{hint}" i]',
            f'input[name*="{hint}" i]',
            f'input[id*="{hint}" i]',
            f'textarea[name*="{hint}" i]',
            f'textarea[id*="{hint}" i]',
        ]
        for selector in selectors:
            try:
                loc = page.locator(selector).first
                if loc.is_visible(timeout=350):
                    loc.fill(value)
                    log(f"[OK] Filled {description}")
                    return True
            except Exception:
                pass

    if required:
        screenshot(page, f"missing-{description}")
        fail(f"Could not find a visible field for {description}. Hints tried: {hints}")
    log(f"[SKIP] Optional field not found: {description}")
    return False


def click_continue(page, stage):
    """Click the visible Continue button, avoiding final-order buttons."""
    button = first_visible([
        page.get_by_role("button", name=re.compile(r"^\s*continue\s*$", re.I)),
        page.locator("button:has-text('Continue')"),
    ])
    if button is None:
        screenshot(page, f"{stage}-continue-not-found")
        fail(f"Continue button was not found at stage: {stage}")
    button.click()
    log(f"[OK] Continue clicked: {stage}")
    wait(page, 1000)


def select_radio(page, description, preferred_text=None):
    """
    Select a radio option. If preferred_text is supplied, first look for a
    radio/card containing that text. Otherwise select the first visible option.
    """
    if preferred_text:
        try:
            container = page.get_by_text(
                re.compile(re.escape(preferred_text), re.I)
            ).first
            if container.is_visible(timeout=700):
                parent = container.locator(
                    "xpath=ancestor::*[self::mat-card or self::mat-list-item or self::div][1]"
                )
                radio = parent.locator(
                    "mat-radio-button, input[type='radio'], [role='radio']"
                ).first
                if radio.is_visible(timeout=700):
                    radio.click()
                    log(f"[OK] Selected {description} matching '{preferred_text}'")
                    return
        except Exception:
            pass

    radios = page.locator(
        "mat-radio-button, input[type='radio'], [role='radio']"
    )
    for index in range(radios.count()):
        radio = radios.nth(index)
        try:
            if radio.is_visible(timeout=300):
                radio.click()
                log(f"[OK] Selected {description} (option {index + 1})")
                return
        except Exception:
            continue

    screenshot(page, f"{description}-radio-not-found")
    fail(f"No selectable radio option was found for {description}")


def ensure_route_contains(page, expected, description):
    wait(page, 800)
    current = page.url.lower()
    if expected.lower() not in current:
        screenshot(page, f"unexpected-page-after-{description}")
        fail(
            f"Expected to reach '{expected}' after {description}, "
            f"but current URL is {page.url}"
        )
    log(f"[OK] Reached {description}: {page.url}")


def register_account(page, base, email, password):
    log("\n[1/8] Registering a fresh test account...")
    response = page.request.post(
        f"{base}/api/Users/",
        data={
            "email": email,
            "password": password,
            "passwordRepeat": password,
            "securityQuestion": {"id": 1},
            "securityAnswer": "blue",
        },
        headers={"Content-Type": "application/json"},
        timeout=20000,
    )
    if response.status not in (200, 201):
        body = response.text()
        fail(
            f"Account registration failed: HTTP {response.status}. "
            f"Response: {body[:400]}"
        )
    log(f"[OK] Registered temporary account: {email}")


def login(page, base, email, password):
    log("\n[1/8] Logging in...")
    page.goto(f"{base}/#/login", wait_until="domcontentloaded")
    wait(page, 1200)
    dismiss_overlays(page)

    fill_first(
        page,
        ["#email", 'input[type="email"]', 'input[placeholder*="email" i]'],
        email,
        "login email",
    )
    fill_first(
        page,
        ["#password", 'input[type="password"]'],
        password,
        "login password",
    )
    click_one(
        page,
        [
            page.get_by_role("button", name=re.compile(r"log\s*in|login", re.I)),
            page.locator('button[type="submit"]'),
        ],
        "Log in",
    )
    wait(page, 1500)
    dismiss_overlays(page)

    if "login" in page.url.lower():
        screenshot(page, "login-failed")
        fail("Login did not complete. Check the screenshot for validation errors.")
    log(f"[OK] Logged in. Current URL: {page.url}")


def add_two_products(page, base):
    log("\n[2/8] Adding exactly two products...")
    page.goto(f"{base}/#/", wait_until="domcontentloaded")
    wait(page, 1600)
    dismiss_overlays(page)

    buttons = page.get_by_role(
        "button", name=re.compile(r"add to basket", re.I)
    )
    if buttons.count() < 2:
        buttons = page.locator('button[aria-label*="Add to Basket" i]')

    if buttons.count() < 2:
        screenshot(page, "not-enough-products")
        fail(
            f"Expected at least two Add to Basket buttons, "
            f"but found {buttons.count()}."
        )

    # Click the first two distinct product buttons. Re-query each time because
    # the page may update its basket counter after every click.
    for number in range(2):
        current_buttons = page.get_by_role(
            "button", name=re.compile(r"add to basket", re.I)
        )
        if current_buttons.count() < 2:
            current_buttons = page.locator(
                'button[aria-label*="Add to Basket" i]'
            )
        current_buttons.nth(number).click()
        wait(page, 650)
        log(f"[OK] Added product {number + 1}/2")

    page.goto(f"{base}/#/basket", wait_until="domcontentloaded")
    wait(page, 1100)
    dismiss_overlays(page)

    # Confirm that the basket has at least two quantity units/items.
    basket_text = page.locator("body").inner_text().lower()
    if "your basket is empty" in basket_text or "empty basket" in basket_text:
        screenshot(page, "basket-empty")
        fail("The basket is empty after adding products.")

    click_one(
        page,
        [
            page.get_by_role("button", name=re.compile(r"checkout", re.I)),
            page.get_by_text(re.compile(r"checkout", re.I)),
        ],
        "Basket checkout",
    )
    wait(page, 1200)


def create_and_select_address(page):
    log("\n[3/8] Creating and selecting the new delivery address...")
    dismiss_overlays(page)

    click_one(
        page,
        [
            page.get_by_role(
                "button",
                name=re.compile(r"add new address|new address|add address", re.I),
            ),
            page.get_by_text(
                re.compile(r"add new address|new address|add address", re.I)
            ),
        ],
        "Add new address",
        required=False,
    )
    wait(page, 500)

    # Juice Shop address form field names vary slightly between releases.
    fill_by_hint(page, ["country"], "Malaysia", "address country", required=False)
    fill_by_hint(
        page, ["name", "recipient"], "COMP3226 Demo Recipient",
        "address recipient",
    )
    fill_by_hint(
        page, ["mobile", "phone"], "0123456789",
        "address mobile number",
    )
    fill_by_hint(
        page, ["zip", "postal"], "81300",
        "address postcode",
    )
    fill_by_hint(
        page, ["address", "street"], "1 Jalan Demo",
        "street address",
    )
    fill_by_hint(page, ["city"], "Johor Bahru", "address city")
    fill_by_hint(page, ["state", "province"], "Johor", "address state")

    # Prefer the native country select if present.
    try:
        country_select = page.locator(
            "select#country, select[name*='country' i]"
        ).first
        if country_select.is_visible(timeout=400):
            country_select.select_option(label="Malaysia")
    except Exception:
        pass

    click_one(
        page,
        [
            page.get_by_role("button", name=re.compile(r"^\s*submit\s*$", re.I)),
            page.get_by_role("button", name=re.compile(r"^\s*save\s*$", re.I)),
        ],
        "Submit new address",
    )
    wait(page, 1200)

    # Select the newly added address by recipient name where possible.
    select_radio(
        page,
        "new delivery address",
        preferred_text="COMP3226 Demo Recipient",
    )
    click_continue(page, "address selection")


def select_delivery_method(page):
    log("\n[4/8] Selecting a delivery method...")
    dismiss_overlays(page)
    select_radio(page, "delivery method")
    click_continue(page, "delivery method selection")


def create_and_select_card(page):
    log("\n[5-7/8] Creating and selecting the dummy test credit card...")
    dismiss_overlays(page)

    click_one(
        page,
        [
            page.get_by_role(
                "button",
                name=re.compile(r"add new card|add card|new card", re.I),
            ),
            page.get_by_text(
                re.compile(r"add new card|add card|new card", re.I)
            ),
        ],
        "Add new payment card",
        required=False,
    )
    wait(page, 500)

    fill_by_hint(
        page, ["name", "cardholder"], "COMP3226 Demo",
        "cardholder name",
    )
    fill_by_hint(
        page, ["card number", "cardnum", "card"], "4111111111111111",
        "test card number",
    )

    # This Juice Shop screen uses Angular Material mat-select dropdowns.
    # Do not use select_option() here: it only works with native HTML selects.
    # The payment form in the supplied screenshot has exactly two
    # Angular Material dropdowns: month first, year second.
    month_value = choose_expiry_dropdown(
        page, "Expiry Month", ["12", "December"], 0
    )
    year_value = choose_expiry_dropdown(
        page, "Expiry Year", ["2030"], 1
    )
    log(f"[CHECK] Selected expiry month: {month_value}")
    log(f"[CHECK] Selected expiry year: {year_value}")

    # Juice Shop's card form normally has no CVC field. If the local version
    # exposes one, populate it with a dummy value.
    fill_by_hint(page, ["cvc", "cvv"], "123", "card CVC", required=False)

    submit_button = first_visible([
        page.get_by_role("button", name=re.compile(r"^\s*submit\s*$", re.I)),
        page.get_by_role("button", name=re.compile(r"^\s*save\s*$", re.I)),
    ])
    if submit_button is None:
        screenshot(page, "card-submit-button-not-found")
        fail("Could not find the payment card Submit button.")

    if not submit_button.is_enabled():
        screenshot(page, "card-submit-disabled")
        fail(
            "The payment card Submit button is still disabled after filling "
            "the fields. Check the expiry dropdown values and required fields."
        )

    submit_button.click()
    log("[OK] Submitted new test card")
    wait(page, 1200)

    # Select the newly created card by its cardholder label where possible.
    select_radio(
        page,
        "new test payment card",
        preferred_text="COMP3226 Demo",
    )
    click_continue(page, "payment-card selection")


def verify_order_summary_and_stop(page, hold_seconds):
    log("\n[8/8] Verifying Order Summary and CAPTCHA...")

    wait(page, 2000)
    body_text = page.locator("body").inner_text().lower()
    summary_visible = (
        "order summary" in body_text
        or "order-summary" in page.url.lower()
    )
    if not summary_visible:
        screenshot(page, "order-summary-not-reached")
        fail(
            "The Order Summary page could not be verified. "
            f"Current URL: {page.url}"
        )

    # the proxy only asks for the CAPTCHA once the order is sent with a high score
    log("Clicking Place your order and pay...")
    with page.expect_response(lambda r: "/checkout" in r.url) as response:
        page.locator("#checkoutButton").click()
    log(f"[HTTP] checkout returned {response.value.status}")
    wait(page, 5000)

    # Check whether the injected callback and Cloudflare API are available.
    # This distinguishes a missing widget from a script-loading or JS error.
    log("\n========== TURNSTILE JAVASCRIPT CHECK ==========")
    try:
        turnstile_status = page.evaluate("""() => ({
            currentURL: window.location.href,
            readyCallback: typeof window.__checkoutTurnstileReady,
            turnstileAPI: typeof window.turnstile,
            turnstileRender: typeof window.turnstile?.render,
            injectedContainer: !!document.getElementById(
                "turnstile-checkout-container"
            ),
            insertionPoint: !!document.getElementById(
                "turnstile-insertion-point"
            ),
            siteKeyElements: document.querySelectorAll("[data-sitekey]").length,
            captchaFrames: document.querySelectorAll(
                'iframe[src*="challenges.cloudflare.com"]'
            ).length
        })""")
        for key, value in turnstile_status.items():
            log(f"[CHECK] {key}: {value}")
    except Exception as exc:
        log(f"[TURNSTILE CHECK ERROR] {type(exc).__name__}: {exc}")

    # Check several common Turnstile/CAPTCHA host and widget patterns.
    captcha_selectors = [
        "#turnstile-checkout-container",
        ".cf-turnstile",
        "[data-sitekey]",
        "[id*='captcha' i]",
        "[class*='captcha' i]",
        "[id*='turnstile' i]",
        "[class*='turnstile' i]",
        "iframe[src*='challenges.cloudflare.com']",
        "iframe[title*='Widget' i]",
        "iframe[title*='CAPTCHA' i]",
    ]

    found = []
    visible_matches = []
    for selector in captcha_selectors:
        try:
            locator = page.locator(selector)
            count = locator.count()
            if count:
                found.append((selector, count))
                for i in range(count):
                    item = locator.nth(i)
                    try:
                        if item.is_visible():
                            visible_matches.append((selector, i))
                    except Exception:
                        pass
        except Exception:
            pass

    # Also inspect child frames. Turnstile may render its visible challenge
    # content inside a cross-origin iframe.
    frame_details = []
    for frame in page.frames:
        try:
            frame_url = frame.url
            if "challenges.cloudflare.com" in frame_url.lower():
                frame_details.append(frame_url)
        except Exception:
            pass

    captcha_exists = bool(found or frame_details)
    captcha_visible = bool(visible_matches or frame_details)

    # Save the required screenshot and a concise DOM diagnostic report.
    screenshot(page, "order-summary-captcha")

    log("\n========== CAPTCHA DIAGNOSTICS ==========")
    log(f"Current URL: {page.url}")
    log(f"Matching CAPTCHA selectors: {found if found else 'NONE'}")
    log(
        "Visible CAPTCHA matches: "
        f"{visible_matches if visible_matches else 'NONE'}"
    )
    log(
        "Cloudflare challenge frames: "
        f"{frame_details if frame_details else 'NONE'}"
    )

    # Print useful DOM evidence if no common CAPTCHA element was detected.
    if not captcha_exists:
        for selector in [
            "script[src*='turnstile']",
            "iframe",
            "[data-sitekey]",
            "[id]",
            "[class]",
        ]:
            locator = page.locator(selector)
            log(f"[DOM] {selector}: {locator.count()} found")
            for i in range(min(locator.count(), 15)):
                element = locator.nth(i)
                try:
                    if element.is_visible() or selector.startswith("script"):
                        outer = element.evaluate("(el) => el.outerHTML")
                        if (
                            selector.startswith("script")
                            or re.search(
                                r"captcha|turnstile|challenge|cloudflare",
                                outer,
                                re.I,
                            )
                            or i < 5
                        ):
                            log(f"[DOM] {selector}[{i}]: {outer[:900]}")
                except Exception:
                    pass

        # Capture browser console errors that may explain a missing widget.
        log("[INFO] Check earlier browser console/page-error messages for "
            "failed Turnstile script loading or JavaScript errors.")

    log("\n========== FINAL CHECK ==========")
    log("Order Summary reached: YES")
    log(f"CAPTCHA element/frame exists: {'YES' if captcha_exists else 'NO'}")
    log(f"CAPTCHA element/frame visible: {'YES' if captcha_visible else 'NO'}")
    log("Place your order and pay clicked: YES")
    log(f"Checkout response: {response.value.status}")

    if not captcha_exists or not captcha_visible:
        log(
            "[WARNING] No recognised CAPTCHA element or Cloudflare challenge "
            "frame was detected after placing the order."
        )

    log(f"Browser will remain open for {hold_seconds} seconds.")
    wait(page, hold_seconds * 1000)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--base-url",
        default="http://127.0.0.1:8080",
        help="Local OWASP Juice Shop URL",
    )
    parser.add_argument(
        "--hold",
        type=int,
        default=45,
        help="Seconds to leave the browser open at the final page",
    )
    parser.add_argument(
        "--headless",
        action="store_true",
        help="Run Chromium without displaying a browser window",
    )
    args = parser.parse_args()

    if args.hold < 0:
        parser.error("--hold cannot be negative")

    base = args.base_url.rstrip("/")
    timestamp = datetime.now().strftime("%Y%m%d%H%M%S")
    email = f"captcha-playwright-{timestamp}@example.com"
    password = "CaptchaDemo!2026"

    log("COMP3226 Juice Shop CAPTCHA checkout demonstration")
    log(f"Target: {base}")
    log(f"Temporary account: {email}")

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(
            headless=args.headless,
            slow_mo=150 if not args.headless else 0,
            args=[] if args.headless else ["--start-maximized"],
        )
        # a fixed viewport renders at 1x and looks blurry on scaled screens
        context = browser.new_context(
            **({"viewport": {"width": 1440, "height": 950}} if args.headless
               else {"no_viewport": True})
        )
        # the window is visible, so stop the presenter's real mouse from
        # being recorded as the bot's movement
        clickthrough = None
        if not args.headless and sys.platform == "win32":
            clickthrough = subprocess.Popen(
                ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass",
                 "-File", str(Path(__file__).with_name("clickthrough.ps1"))],
                stdout=subprocess.DEVNULL,
            )
        page = context.new_page()
        page.set_default_timeout(8000)

        # Diagnostic logging for checkout and Turnstile network activity.
        page.on(
            "response",
            lambda response: log(
                f"[HTTP] {response.status} {response.url}"
            ) if (
                "checkout" in response.url.lower()
                or "turnstile" in response.url.lower()
                or "challenges.cloudflare.com" in response.url.lower()
            ) else None,
        )

        # Log browser console messages so Turnstile errors are not filtered out.
        page.on(
            "console",
            lambda message: log(
                f"[BROWSER CONSOLE] {message.type}: {message.text}"
            ),
        )

        page.on(
            "pageerror",
            lambda error: log(f"[PAGE ERROR] {error}"),
        )

        page.on(
            "requestfailed",
            lambda request: log(
                f"[REQUEST FAILED] {request.url} | {request.failure}"
            ),
        )

        try:
            register_account(page, base, email, password)
            login(page, base, email, password)
            add_two_products(page, base)
            create_and_select_address(page)
            select_delivery_method(page)
            create_and_select_card(page)
            verify_order_summary_and_stop(page, args.hold)

        except (RuntimeError, PlaywrightTimeoutError) as exc:
            log(f"\n[STOPPED] {type(exc).__name__}: {exc}")
            screenshot(page, "stopped-for-inspection")
            log("Browser will remain open for 15 seconds for inspection.")
            wait(page, 15000)

        except Exception as exc:
            log(f"\n[UNEXPECTED ERROR] {type(exc).__name__}: {exc}")
            screenshot(page, "unexpected-error")
            wait(page, 15000)

        finally:
            if clickthrough:
                clickthrough.terminate()
            context.close()
            browser.close()


if __name__ == "__main__":
    main()
