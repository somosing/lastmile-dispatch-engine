"""Provision an isolated test depot and exercise the mobile warehouse workflow."""

import csv
import json
import os
import sys
from secrets import token_hex, token_urlsafe


def setup():
    from dispatch_engine import identity, grocery, depot
    from dispatch_engine.storage import Session

    suffix = token_hex(8)
    email = f"admin-{suffix}@example.test"
    identity.create_organisation("Picking " + suffix, email, token_urlsafe(24))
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
    info = {}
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
        assert not errors, errors
        print("PASS mobile checkout, wrong SKU, scan, resume, pack")


if __name__ == "__main__":
    setup() if sys.argv[1:] == ["--setup"] else smoke()
