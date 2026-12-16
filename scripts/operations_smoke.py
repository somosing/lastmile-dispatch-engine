"""Run against the loopback delivery demo with a 390px mobile viewport."""

import os
from uuid import uuid4
from playwright.sync_api import sync_playwright

base = "http://127.0.0.1:" + str(int(os.getenv("DEMO_PORT", "8000")))
with sync_playwright() as pw:
    b = pw.chromium.launch(executable_path=os.getenv("CHROMIUM_PATH"))
    p = b.new_page(viewport={"width": 390, "height": 844})
    p.set_default_timeout(10000)
    p.goto(base + "/operations")

    def click(name, expect_error=False):
        p.get_by_role("button", name=name, exact=True).first.click()
        p.wait_for_function("!busy")
        error = p.locator("#error").inner_text()
        if expect_error:
            assert "Route changed" in error, error
        else:
            assert not error, error
        assert p.evaluate("document.documentElement.scrollWidth<=innerWidth"), name

    for name in (
        ["New wave", "Load 4 sample orders"]
        + ["Advance each order one step"] * 3
        + [
            "Optimize & dispatch",
            "Open driver route",
            "Arrived",
            "Customer absent",
            "Care",
            "History",
        ]
    ):
        click(name)
    assert "CUSTOMER_UNAVAILABLE" in p.locator("#history0").inner_text()
    p.locator("#delay0").fill("240")
    click("Compare retries")
    assert "No feasible retry" in p.locator("#plan0").inner_text()
    p.locator("#delay0").fill("5")
    click("Compare retries")
    if os.getenv("OPS_SCREENSHOT"):
        p.set_viewport_size({"width": 1040, "height": 944})
        p.evaluate("window.scrollTo(0,0)")
        p.screenshot(path=os.environ["OPS_SCREENSHOT"])
        p.set_viewport_size({"width": 390, "height": 844})
    # Simulate another device completing a stop before Care publishes.
    other = p.evaluate("data.stops[1]")
    response = p.request.post(
        base + "/v1/deliveries/" + other["id"] + "/events",
        headers={"Authorization": "Bearer demo-driver-token"},
        data=dict(event_id=str(uuid4()), expected_version=other["version"], action="delivered"),
    )
    assert response.ok, response.text()
    click("Publish to driver", True)
    click("Refresh")
    p.locator("#delay0").fill("0")
    click("Compare retries")
    sequence = p.evaluate("proposal.sequence")
    click("Publish to driver")
    assert (
        p.evaluate("data.stops.filter(d=>d.status!=='DELIVERED').map(d=>d.order_ref)") == sequence
    )
    for i in range(3):
        click("Arrived")
        click("Delivered")
    assert p.evaluate("data.stops.every(d=>d.status==='DELIVERED')")
    print("PASS: blocked infeasible and stale plans, published revision, completed 4 stops")
    b.close()
