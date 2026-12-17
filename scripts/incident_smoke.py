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
    click("Publish adaptive plan")
    click("Preview recovery")
    print(page.locator("#impact").inner_text()[:180])
    assert page.locator("#impact").inner_text()
    click("Apply recovery")
    assert page.evaluate("board.config.incidents.length") == 1
    assert page.evaluate("board.trips.every(t=>t.van!==0 || t.load_start>=5400)")
    page.select_option("#kind", "traffic")
    click("Preview recovery")
    print(page.locator("#impact").inner_text()[:180])
    click("Apply recovery")
    assert page.evaluate("board.config.speed_kmh") == 15
    click("Next departure")
    click("Release due routes")
    assert page.evaluate("board.trips.some(t=>t.wave_id)")
    print("PASS: breakdown, traffic slowdown and release")
    browser.close()
