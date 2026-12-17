"""Read keys from a freshly seeded demo depot on stdin. Requires Playwright."""

import os
import sys

from playwright.sync_api import sync_playwright

keys = dict(line.split() for line in sys.stdin if line.strip())
base = os.getenv("OPS_URL", "http://127.0.0.1:8000")

with sync_playwright() as pw:
    browser = pw.chromium.launch(executable_path=os.getenv("CHROMIUM_PATH"))
    page = browser.new_page(viewport={"width": 1440, "height": 1000})
    errors = []
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    page.goto(base + "/ops")
    page.get_by_role("button", name="Use demo key").click()
    page.get_by_label("Dispatch key").fill(keys["customer-1"])
    page.get_by_role("button", name="Sign in").click()
    page.get_by_role("alert").wait_for()
    page.get_by_label("Dispatch key").fill(keys["dispatch-1"])
    page.get_by_role("button", name="Sign in").click()
    page.get_by_role("heading", name="Operations overview").wait_for()
    assert page.get_by_role("heading", name="Vehicle workload").is_visible()
    assert page.get_by_role("button", name="Select MS-").count() > 0
    page.get_by_label("Filter routes by driver").select_option("driver-1")
    page.get_by_label("Zoom in").click()
    page.get_by_label("Zoom out").click()
    page.get_by_label("Filter routes by driver").select_option("all")
    if os.getenv("OPS_SCREENSHOT"):
        page.screenshot(path=os.environ["OPS_SCREENSHOT"], full_page=True)
    page.get_by_role("button", name="View all").click()
    page.locator("tbody button").first.click()
    assert page.get_by_role("dialog").is_visible()
    page.get_by_label("Close order details").click()
    page.get_by_role("button", name="Forecast", exact=True).click()
    page.get_by_role("heading", name="Hourly demand forecast").wait_for()
    page.get_by_role("heading", name="Demand by hour").wait_for()
    assert page.locator(".forecast-bar").count() == 24
    page.get_by_role("button", name="Warehouse", exact=True).click()
    assert page.get_by_role("table").is_visible()
    page.get_by_role("button", name="Plan & assign").click()
    page.get_by_role("button", name="Overview", exact=True).click()
    page.get_by_role("heading", name="Operations overview").wait_for()
    page.set_viewport_size({"width": 390, "height": 844})
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.get_by_role("button", name="Sign out").click()
    page.get_by_role("heading", name="Operations sign in").wait_for()
    assert not errors, errors
    print(
        "PASS: dispatcher sign-in, route map, filters, order details, planning, mobile and sign-out"
    )
    browser.close()
