"""Create a disposable test organisation or test it with Chromium using stdin."""

import json
import os
import sys
from secrets import token_urlsafe
from uuid import uuid4


def setup():
    from dispatch_engine.identity import create_organisation

    suffix = uuid4().hex[:12]
    email = f"admin-{suffix}@example.test"
    password = token_urlsafe(24)
    create_organisation("Browser test " + suffix, email, password)
    print(
        json.dumps(
            dict(
                email=email,
                password=password,
                customer="customer-" + suffix + "@example.test",
                customer_password=token_urlsafe(24),
            )
        )
    )


def smoke():
    from playwright.sync_api import sync_playwright

    info = json.load(sys.stdin)
    base = os.getenv("OPS_URL", "http://127.0.0.1:8000")
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.getenv("CHROMIUM_PATH"))
        admin = browser.new_page()
        admin.goto(base + "/ops")
        admin.get_by_label("Email", exact=True).fill(info["email"])
        admin.get_by_label("Password", exact=True).fill(info["password"])
        admin.get_by_role("button", name="Sign in").click()
        admin.get_by_role("heading", name="Operations overview").wait_for()
        admin.get_by_role("button", name="Organisation", exact=True).click()
        admin.get_by_role("combobox", name="Role").select_option("driver")
        driver = "driver-" + info["customer"]
        admin.get_by_label("Email", exact=True).fill(driver)
        admin.get_by_label("Initial password").fill(token_urlsafe(24))
        admin.get_by_role("button", name="Create member").click()
        admin.get_by_text(driver, exact=True).wait_for()
        admin.get_by_role("combobox", name="Role").select_option("customer")
        admin.get_by_label("Email", exact=True).fill(info["customer"])
        admin.get_by_label("Initial password").fill(info["customer_password"])
        admin.get_by_role("button", name="Create member").click()
        admin.get_by_text(info["customer"], exact=True).wait_for()
        customer = browser.new_page()
        customer.goto(base + "/console")
        customer.get_by_role("button", name="Sign in with email").click()
        customer.get_by_label("Email", exact=True).fill(info["customer"])
        customer.get_by_label("Password", exact=True).fill(info["customer_password"])
        customer.get_by_role("button", name="Sign in", exact=True).click()
        customer.get_by_role("button", name="Place order").click()
        customer.get_by_text("MS-1001").wait_for()
        admin.get_by_role("button", name="Orders", exact=True).click()
        admin.get_by_role("button", name="MS-1001", exact=True).wait_for()
        customer.get_by_role("button", name="Change password").click()
        customer.get_by_label("Current password").fill(info["customer_password"])
        customer.get_by_label("New password").fill(token_urlsafe(24))
        customer.get_by_role("button", name="Save and sign out").click()
        customer.get_by_role("button", name="Sign in with email").wait_for()
        admin.get_by_role("button", name="Sign out").click()
        admin.get_by_role("heading", name="Operations sign in").wait_for()
        browser.close()
    print("PASS: organisation admin, member creation, customer order, password change and sign-out")


if __name__ == "__main__":
    setup() if "--setup" in sys.argv else smoke()
