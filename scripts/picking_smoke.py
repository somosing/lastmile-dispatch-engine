"""Provision an isolated test depot and exercise the mobile warehouse workflow."""

import csv
from datetime import datetime, timedelta, timezone
import json
import os
import sys
from secrets import token_hex, token_urlsafe


def setup():
    from dispatch_engine import identity, grocery, depot
    from dispatch_engine.storage import Session

    suffix = token_hex(8)
    email = f"admin-{suffix}@example.test"
    password = token_urlsafe(24)
    identity.create_organisation("Picking " + suffix, email, password)
    with Session.begin() as s:
        admin = s.query(identity.Identity).filter_by(email=email).one()
        with grocery.files("dispatch_engine").joinpath("groceries.csv").open(encoding="utf-8") as f:
            grocery.load_catalog(
                s,
                s.get(depot.Depot, admin.depot),
                admin,
                [grocery.Article(**r) for r in csv.DictReader(f)],
            )
        s.expunge(admin)
    info = {"admin": dict(email=email, password=password)}
    for role in ["customer", "warehouse", "driver"]:
        info[role] = dict(email=f"{role}-{suffix}@example.test", password=token_urlsafe(24))
        identity.create_member(identity.MemberCreate(role=role, **info[role]), admin)
    print(json.dumps(info))


def smoke():
    from playwright.sync_api import sync_playwright

    info = json.load(sys.stdin)
    base = os.getenv("OPS_URL", "http://127.0.0.1:8000")
    with sync_playwright() as pw:
        b = pw.chromium.launch(executable_path=os.getenv("CHROMIUM_PATH"))
        p = b.new_page(viewport={"width": 390, "height": 844})
        p.set_default_timeout(6000)
        errors = []
        p.on("pageerror", lambda error: errors.append(error))

        def signin(role, path):
            page = b.new_page(timezone_id="UTC")
            page.set_default_timeout(16000)
            page.on("pageerror", lambda e: errors.append(e))
            page.goto(base + path)
            page.get_by_label("Email", exact=True).fill(info[role]["email"])
            page.get_by_label("Password", exact=True).fill(info[role]["password"])
            page.get_by_role("button", name="Sign in", exact=True).click()
            return page

        ops = signin("admin", "/ops")
        ops.get_by_role("button", name="Organisation", exact=True).click()
        ops.locator('textarea[name="rows"]').fill("48143;Teststraße 1;51.962;7.631")
        ops.get_by_text("Add addresses").click()
        ops.get_by_text("Only accept listed", exact=False).click()
        stamp = datetime.now(timezone.utc)
        ops.fill('[name="vehicle"]', "MS-01")
        for field, hours in (("start", -1), ("end", 4)):
            ops.fill(
                f'[name="{field}"]', (stamp + timedelta(hours=hours)).strftime("%Y-%m-%dT%H:%M")
            )
        ops.get_by_text("Add shift", exact=True).click()
        ops.get_by_text("Require an active shift", exact=False).click()
        ops.get_by_text("Generate invoice drafts", exact=False).click()
        ops.get_by_label("Issuer and postal address").fill("Test GmbH, Testweg 1")
        ops.get_by_label("Tax reference").fill("TEST-ONLY")
        ops.get_by_label("Deposit rate", exact=False).fill("1900")
        ops.get_by_label("SKU and rate", exact=False).fill("W01=1900\nB01=700")
        ops.get_by_text("Save depot settings").click()
        ops.get_by_text("Saved · applies", exact=False).wait_for()
        ops.get_by_role("button", name="Overview", exact=True).click()
        p.goto(base + "/shop")
        p.fill("#email", info["customer"]["email"])
        p.fill("#pw", info["customer"]["password"])
        p.click("#login button")
        p.locator("article").filter(has_text="Mineralwasser Classic").locator("button").click()
        p.locator("article").filter(has_text="Haferflocken").locator("button").click()
        assert p.evaluate("document.documentElement.scrollWidth<=innerWidth")
        p.fill("#street", "Teststraße 1")
        p.click("#send")
        p.get_by_text("MS-1001", exact=False).wait_for()
        customer = p
        p = b.new_page(viewport={"width": 390, "height": 844})
        p.on("pageerror", lambda e: errors.append(e))
        p.set_default_timeout(18000)
        p.goto(base + "/console")
        p.click("#toggle-auth")
        p.fill("#email", info["warehouse"]["email"])
        p.fill("#password", info["warehouse"]["password"])
        p.click("#auth .primary")
        p.get_by_text("Start picking").click()
        p.get_by_text("Verify items").click()
        assert p.is_disabled("#finish")

        def scan(sku, result):
            p.fill("#code", sku)
            p.press("#code", "Enter")
            p.locator("#scan-note").filter(has_text=result).wait_for()
            p.wait_for_selector("#code:enabled")

        scan("W02", "does not belong")
        scan("w01", "W01 added")
        p.get_by_text("Save & close").click()
        p.get_by_text("Verify items").click()
        p.get_by_text("1 of 2 units").wait_for()
        scan("B01", "B01 added")
        assert p.is_enabled("#finish")
        assert p.evaluate(
            "document.querySelector('#picker').scrollWidth<=document.querySelector('#picker').clientWidth"
        )
        p.click("#finish")
        p.locator(".chip").filter(has_text="packed").wait_for()
        ops.get_by_text("Plan & assign").click()
        ops.get_by_text("Replan from GPS").wait_for()
        driver = signin("driver", "/driver")
        driver.set_viewport_size({"width": 390, "height": 844})
        driver.get_by_text("Open in maps").wait_for()
        driver.get_by_text("MS-01", exact=False).wait_for()
        driver.context.grant_permissions(["geolocation"])
        driver.context.set_geolocation({"latitude": 51.9601, "longitude": 7.6302, "accuracy": 10})
        driver.get_by_text("Share location", exact=True).click()
        driver.get_by_text("Sharing · last sent", exact=False).wait_for()
        with ops.expect_response(lambda r: r.url.endswith("/replan")) as planned:
            ops.get_by_text("Replan from GPS").click()
        assert planned.value.ok
        driver.get_by_text("Stop sharing").click()
        # Wait for the driver poll to observe the new version before collecting cash.
        with driver.expect_response(lambda r: r.url.endswith("/v1/depot")):
            pass
        driver.get_by_label("Empty packs", exact=False).fill("1")
        driver.get_by_role("button", name="Confirm", exact=False).click()
        driver.get_by_text("No active deliveries.").wait_for()
        p.get_by_text("Count cash & empties").click()
        p.fill("#amount", "7.98")
        p.fill("#returns input", "1")
        p.get_by_text("Record handover").click()
        p.get_by_text("Handover matched").wait_for()
        ops.get_by_text("0 pending · 0 discrepancies", exact=False).wait_for()
        customer.get_by_text("Beleg ·", exact=False).click(timeout=15000)
        customer.get_by_text("Bar bezahlt", exact=False).wait_for()
        assert "Rechnungsentwurf" in customer.locator("#receipt").inner_text()
        assert "7,98" in customer.locator("#receipt").inner_text()
        assert not errors, errors
        print(
            "PASS mobile checkout, wrong SKU, scan, resume, pack, dispatch, cash, empties, handover, receipt"
        )


if __name__ == "__main__":
    setup() if sys.argv[1:] == ["--setup"] else smoke()
