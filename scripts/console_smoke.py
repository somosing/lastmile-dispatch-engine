"""Supply the output of the demo_depot command on stdin."""

import sys, os
from playwright.sync_api import sync_playwright

keys = dict(line.split() for line in sys.stdin if line.strip())
with sync_playwright() as pw:
    browser = pw.chromium.launch(executable_path=os.getenv("CHROMIUM_PATH"))

    def click(page, label):
        page.get_by_role("button", name=label, exact=True).first.click(timeout=4000)
        page.wait_for_function("!busy")
        assert not page.locator("#error").inner_text(), page.locator("#error").inner_text()

    def login(role):
        p = browser.new_page(viewport={"width": 390, "height": 844})
        p.goto("http://127.0.0.1:" + os.getenv("DEMO_PORT", "8000") + "/console")
        p.fill("#key", keys[role + "-1"])
        click(p, "Sign in")
        return p

    c = login("customer")
    click(c, "Place order")
    w = login("warehouse")
    click(w, "Start picking")
    click(w, "Confirm packed")
    d = login("dispatch")
    click(d, "Plan & assign")
    r = login("driver")
    click(r, "Customer absent")
    care = login("care")
    click(care, "Authorize retry")
    click(r, "Refresh")
    click(r, "Delivered")
    click(c, "Refresh")
    assert c.locator(".chip").inner_text() == "delivered"
    click(c, "Place order")
    click(w, "Refresh")
    click(w, "Start picking")
    click(w, "Confirm packed")
    click(d, "Refresh")
    click(d, "Plan & assign")
    click(r, "Refresh")
    click(r, "Customer absent")
    click(d, "Refresh")
    assert "Needs attention · 1" in d.locator("#overview").inner_text()
    assert d.evaluate("document.documentElement.scrollWidth<=innerWidth")
    click(care, "Refresh")
    click(care, "Request return")
    click(w, "Refresh")
    click(w, "Confirm crates received")
    click(c, "Refresh")
    assert c.locator(".chip").last.inner_text() == "returned"
    click(d, "Day simulation")
    assert d.locator(".bars").count() == 10
    assert d.evaluate("document.documentElement.scrollWidth<=innerWidth")
    d.set_viewport_size({"width": 1080, "height": 920})
    if os.getenv("DAY_SCREENSHOT"):
        d.screenshot(path=os.environ["DAY_SCREENSHOT"], full_page=True)
    print("PASS: five roles, retry, delivery, physical return, day comparison")
    browser.close()
