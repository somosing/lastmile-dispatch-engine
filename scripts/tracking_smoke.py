"""Exercise opt-in tracking with synthetic browser coordinates and seeded keys on stdin."""

import os
import sys
from playwright.sync_api import sync_playwright

keys = dict(line.split() for line in sys.stdin if line.strip())
base = os.getenv("OPS_URL", "http://127.0.0.1:8000")
with sync_playwright() as pw:
    browser = pw.chromium.launch(executable_path=os.getenv("CHROMIUM_PATH"))
    context = browser.new_context(
        viewport={"width": 390, "height": 844},
        geolocation={"latitude": 51.960, "longitude": 7.630, "accuracy": 20},
        permissions=["geolocation"],
    )
    driver = context.new_page()
    driver.goto(base + "/driver")
    driver.get_by_role("button", name="Use demo key").click()
    driver.get_by_label("Driver key").fill(keys["driver-1"])
    driver.get_by_role("button", name="Sign in").click()
    driver.get_by_role("heading", name="My deliveries").wait_for()
    driver.get_by_role("button", name="Share location").click()
    driver.get_by_role("heading", name="Sharing · last sent", exact=False).wait_for()
    dispatch = context.new_page()
    dispatch.goto(base + "/ops")
    dispatch.get_by_role("button", name="Use demo key").click()
    dispatch.get_by_label("Dispatch key").fill(keys["dispatch-1"])
    dispatch.get_by_role("button", name="Sign in").click()
    dispatch.get_by_text("driver-1", exact=True).first.wait_for()
    driver.get_by_role("button", name="Stop sharing").click()
    driver.get_by_role("heading", name="Location off").wait_for()
    dispatch.get_by_role("button", name="Refresh", exact=True).click()
    dispatch.get_by_text("driver-1", exact=True).first.wait_for(state="hidden")
    assert driver.evaluate("document.documentElement.scrollWidth <= innerWidth")
    context.close()
    browser.close()
print("PASS: mobile driver opt-in, dispatch position and stop sharing")
