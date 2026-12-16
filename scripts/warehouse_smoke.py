"""Check the shared warehouse and delivery handoff in a browser."""

import os
from playwright.sync_api import sync_playwright

base = "http://127.0.0.1:" + str(int(os.getenv("DEMO_PORT", "8000")))
with sync_playwright() as pw:
    browser = pw.chromium.launch(executable_path=os.getenv("CHROMIUM_PATH"))
    page = browser.new_page(viewport={"width": 390, "height": 844})
    page.set_default_timeout(10000)
    page.goto(base + "/warehouse")

    def click(name):
        page.get_by_role("button", name=name, exact=True).first.click()
        page.wait_for_function("!busy")
        assert not page.locator("#error").inner_text(), page.locator("#error").inner_text()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), name

    click("Create depot")
    click("Load 8 sample orders")
    assert page.evaluate("data.orders.length") == 8
    if os.getenv("OPS_SCREENSHOT"):
        page.set_viewport_size({"width": 1040, "height": 900})
        page.evaluate("window.scrollTo(0,0)")
        page.screenshot(path=os.environ["OPS_SCREENSHOT"])
        page.set_viewport_size({"width": 390, "height": 844})
    click("+60 min")
    options = page.locator(".selectOrder")
    assert options.count() >= 2
    options.nth(0).check()
    options.nth(1).check()
    click("Dispatch selected to driver")
    assert page.evaluate("data.orders.filter(o=>o.wave_id).length") == 2
    page.get_by_role("link", name="Open wave").first.click()
    page.wait_for_function("!busy")
    page.get_by_role("button", name="Open driver route").click()
    page.wait_for_function("!busy")
    for _ in range(2):
        click("Arrived")
        click("Delivered")
    assert page.evaluate("data.stops.every(d=>d.status==='DELIVERED')")
    print("PASS: shared warehouse, simulated clock, handoff and two deliveries")
    browser.close()
