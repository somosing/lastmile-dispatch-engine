"""Supply the output of the demo_depot command on stdin."""

import sys, os
from playwright.sync_api import expect, sync_playwright

keys = dict(line.split() for line in sys.stdin if line.strip())
with sync_playwright() as pw:
    browser = pw.chromium.launch(executable_path=os.getenv("CHROMIUM_PATH"))

    def click(page, label):
        post = label in {
            "Place order",
            "Start picking",
            "Confirm packed",
            "Plan & assign",
            "Customer absent",
            "Authorize retry",
            "Delivered",
            "Request return",
            "Confirm crates received",
        }
        with page.expect_response(
            lambda r: "/v1/depot" in r.url and r.request.method == ("POST" if post else "GET")
        ) as response:
            page.get_by_role("button", name=label, exact=True).first.click(timeout=10000)
        assert response.value.ok, response.value.status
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
    expect(c.locator(".chip")).to_have_text("delivered")
    click(c, "Place order")
    click(w, "Refresh")
    click(w, "Start picking")
    click(w, "Confirm packed")
    click(d, "Refresh")
    click(d, "Plan & assign")
    click(r, "Refresh")
    click(r, "Customer absent")
    click(d, "Refresh")
    expect(d.locator("#overview")).to_contain_text("Needs attention · 1")
    assert d.evaluate("document.documentElement.scrollWidth<=innerWidth")
    click(care, "Refresh")
    click(care, "Request return")
    click(w, "Refresh")
    click(w, "Confirm crates received")
    click(c, "Refresh")
    expect(c.locator(".chip").last).to_have_text("returned")
    click(d, "Day simulation")
    expect(d.locator(".bars")).to_have_count(10)
    assert d.evaluate("document.documentElement.scrollWidth<=innerWidth")
    d.set_viewport_size({"width": 1080, "height": 920})
    if os.getenv("DAY_SCREENSHOT"):
        d.screenshot(path=os.environ["DAY_SCREENSHOT"], full_page=True)
    print("PASS: five roles, retry, delivery, physical return, day comparison")
    browser.close()
