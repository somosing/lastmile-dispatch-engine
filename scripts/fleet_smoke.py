"""Exercise fleet planning and an assigned driver's route in a browser."""

import os
from playwright.sync_api import sync_playwright

base = "http://127.0.0.1:" + str(int(os.getenv("DEMO_PORT", "8000")))
with sync_playwright() as pw:
    browser = pw.chromium.launch(executable_path=os.getenv("CHROMIUM_PATH"))
    page = browser.new_page(viewport={"width": 390, "height": 844})
    page.set_default_timeout(20000)
    page.goto(base + "/fleet")

    def click(label):
        page.get_by_role("button", name=label, exact=True).first.click()
        page.wait_for_function("!busy")
        error = page.locator("#message")
        if error.count():
            assert not error.inner_text(), error.inner_text()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), label

    click("Create fleet board")
    click("Refresh board")
    click("Load 10 sample orders")
    click("Compare plans")
    assert page.evaluate("preview.adaptive.routes.length") >= 2
    if os.getenv("OPS_SCREENSHOT"):
        page.set_viewport_size({"width": 1080, "height": 1000})
        page.evaluate("window.scrollTo(0,0)")
        page.screenshot(path=os.environ["OPS_SCREENSHOT"], full_page=True)
        page.set_viewport_size({"width": 390, "height": 844})
    click("Publish adaptive plan")
    for _ in range(3):
        if not page.evaluate("board.trips.some(t=>t.status==='planned')"):
            break
        click("Next departure")
        click("Release due routes")
    assert page.evaluate("board.trips.every(t=>t.status==='released')")
    page.get_by_role("link", name="Open driver wave for van 2").click()
    page.wait_for_function("!busy")
    page.get_by_role("button", name="Open driver route").click()
    page.wait_for_function("!busy")
    assert page.evaluate("assignedDriver") == "driver-2"
    assert page.evaluate("data.stops.every(d=>d.driver_id==='driver-2')")
    page.get_by_role("button", name="Arrived").first.click()
    page.wait_for_function("!busy")
    page.get_by_role("button", name="Delivered").first.click()
    page.wait_for_function("!busy")
    assert page.evaluate("data.stops.some(d=>d.status==='DELIVERED')")
    print("PASS: multi-van plan, shared bays, release and driver 2 delivery")
    browser.close()
