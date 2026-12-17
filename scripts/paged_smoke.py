"""Browser smoke test on an isolated temporary database. Requires the browser group."""

import os
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from secrets import token_urlsafe
from urllib.request import urlopen
from uuid import uuid4

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from dispatch_engine import api, identity, depot
from history_benchmark import seed


def main():
    from playwright.sync_api import sync_playwright

    with tempfile.TemporaryDirectory(prefix="lastmile-browser-") as directory:
        url = f"sqlite:///{Path(directory) / 'test.db'}"
        engine = create_engine(url)
        depot.Base.metadata.create_all(engine)
        sessions = sessionmaker(engine, expire_on_commit=False)
        password = token_urlsafe(24)
        with sessions.begin() as s:
            tenant = seed(s, 6200)
            s.add(identity.Organisation(depot=tenant, name="Synthetic browser test"))
            s.flush()
            password_hash = identity.hash_password(password)
            for role in ("dispatch", "customer", "warehouse"):
                s.add(
                    identity.Identity(
                        id=str(uuid4()),
                        depot=tenant,
                        email=f"{role}@example.test",
                        name=f"{role}-1",
                        role=role,
                        admin=role == "dispatch",
                        active=True,
                        password_hash=password_hash,
                    )
                )
        from dispatch_engine.seed_depot import seed as seed_route
        from unittest.mock import patch

        with patch.object(depot, "Session", sessions):
            keys = depot.provision()
            seed_route(keys)
        engine.dispose()
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        env = dict(os.environ, DATABASE_URL=url, DEPLOYMENT_MODE="local")
        base = f"http://127.0.0.1:{port}"
        with open(Path(directory) / "server.log", "w+") as log:
            proc = subprocess.Popen(
                [
                    sys.executable,
                    "-m",
                    "uvicorn",
                    "dispatch_engine.api:app",
                    "--host",
                    "127.0.0.1",
                    "--port",
                    str(port),
                ],
                env=env,
                stdout=log,
                stderr=log,
            )
            try:
                for _ in range(100):
                    if proc.poll() is not None:
                        raise RuntimeError("API stopped during startup")
                    try:
                        with urlopen(base + "/health/ready", timeout=1):
                            break
                    except OSError:
                        time.sleep(0.1)
                else:
                    raise RuntimeError("API did not start")
                with sync_playwright() as pw:
                    browser = pw.chromium.launch(executable_path=os.getenv("CHROMIUM_PATH"))
                    errors = []

                    def sign_in(role, path):
                        page = browser.new_page()
                        page.set_default_timeout(20000)
                        page.on("pageerror", lambda e: errors.append(str(e)))
                        page.goto(base + path)
                        if path in ("/shop", "/console"):
                            if path == "/console":
                                page.click("#toggle-auth")
                            page.locator("#email").fill(role + "@example.test")
                            page.locator("#pw" if path == "/shop" else "#password").fill(password)
                            page.locator(
                                "#login button" if path == "/shop" else "#auth .primary"
                            ).click()
                        else:
                            page.get_by_label("Email", exact=True).fill(role + "@example.test")
                            page.get_by_label("Password", exact=True).fill(password)
                            page.get_by_role("button", name="Sign in", exact=True).click()
                        return page

                    ops = sign_in("dispatch", "/ops")
                    ops.get_by_role("button", name="Orders", exact=True).click()
                    older = ops.get_by_role("button", name="Load older orders")
                    older.wait_for()
                    before = ops.locator("tbody tr").count()
                    older.click()
                    ops.wait_for_function(
                        "(n)=>document.querySelectorAll('tbody tr').length>n", arg=before
                    )
                    ops.get_by_role("button", name="Overview", exact=True).click()
                    ops.get_by_text("Review payments and returns").click()
                    resolve = ops.get_by_role("button", name="Resolve discrepancy").first
                    resolve.wait_for()
                    form = resolve.locator("..")
                    form.locator("input").fill("Reconciled with supervisor")
                    resolve.click()
                    ops.get_by_role("status").filter(has_text="Resolved MS-").wait_for()
                    shop = sign_in("customer", "/shop")
                    more = shop.get_by_text("Ältere Bestellungen laden")
                    more.wait_for()
                    before = shop.locator("#orders article").count()
                    more.click()
                    shop.wait_for_function(
                        "(n)=>document.querySelectorAll('#orders article').length>n", arg=before
                    )
                    warehouse = sign_in("warehouse", "/console")
                    warehouse.get_by_text("Load older orders").click()
                    driver = browser.new_page()
                    driver.set_default_timeout(12000)
                    driver.on("pageerror", lambda e: errors.append(str(e)))
                    driver.goto(base + "/driver")
                    driver.get_by_text("Use demo key").click()
                    driver.get_by_label("Driver key").fill(keys["driver-1"])
                    driver.get_by_text("Sign in", exact=True).click()
                    button = driver.get_by_text("Confirm delivery", exact=True)
                    button.wait_for()
                    driver.context.set_offline(True)
                    button.click()
                    driver.get_by_text("Stop saved on this device",exact=False).wait_for()
                    saved = driver.evaluate("JSON.stringify(localStorage)")
                    assert keys["driver-1"] not in saved and "command_id" in saved
                    driver.context.set_offline(False)
                    driver.wait_for_function("() => localStorage.length === 0")
                    driver.get_by_role("status").wait_for(state="hidden")
                    print("PASS offline delivery and automatic sync")
                    assert not errors, errors
                    browser.close()
                print(
                    "PASS paginated operations, discrepancy resolution, customer and warehouse history"
                )
            finally:
                proc.terminate()
                proc.wait(timeout=10)


if __name__ == "__main__":
    main()
