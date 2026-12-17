# Grocery fulfilment

For a fresh, isolated installation, run the following in the repository. Stop other Compose projects using the same ports first. A new project name creates separate PostgreSQL and Redis volumes. For an existing installation, use the [maintenance procedure](production-readiness.md) before crossing schema 0010. Version 0011 adds products and stock movements. Its downgrade refuses to discard a populated catalogue.

```bash
sudo docker compose -p markt up -d --build --wait
sudo docker compose -p markt exec api python -m dispatch_engine.create_organisation --name "Markt Münster" --email admin@example.test
sudo docker compose -p markt exec api python -m dispatch_engine.grocery --admin admin@example.test
```

Sign in at [Operations](http://127.0.0.1:8000/ops) with the administrator email and password. Under Organisation create one account each for driver, warehouse, customer and Care. Use unique emails. The administrator also handles dispatch. The random demo key workflow is separate. The sample catalogue is optional for other organisations. An administrator may instead POST an array of articles to `/v1/depot/catalog` using the CSV fields and numeric JSON values. Existing SKU collisions roll back the import.

1. In [Markt](http://127.0.0.1:8000/shop), sign in as the customer. Add a case of W01 and two B01. Enter a fictional street with house number and select the postcode. Goods cost €8.97 and Pfand is €3.30. The server verifies the €12.27 total and reserves the individual items only if the capacity check passes.
2. In [the warehouse console](http://127.0.0.1:8000/console), choose email login. Check SKU, quantity and pack, then choose Start picking → Verify items. Enter W01 once and B01 twice, pressing Enter after each unit. Choose Confirm packed. Inventory actions below the list handle receipts, damage and inspected returns. The legacy free-crates counter is separate from product inventory.
3. In Operations choose Plan & assign. In [the driver app](http://127.0.0.1:8000/driver) the assigned driver sees the address and products. Report delivery or absence. An absence hides the address until a retry is authorised.
4. Care uses the role console to arrange a retry or request a return. Warehouse receipt moves returned products into inspection hold. Release suitable items or discard them. A cancellation before picking restores stock directly.

## Assumptions and limitations

The 48 starter articles use invented prices, quantities and estimated shipping weights. Deposit amounts are SKU inputs. The case and oats formats were informed by [flaschenpost](https://www.flaschenpost.de/aera) and [Flink](https://www.goflink.com/shop/de-DE/product/rewe-bio-zarte-haferflocken-500g-11016373). Verify every article against the actual supplier before use. No retailer feed or affiliation is implied.

An article over 10 kg or with at least €1.50 deposit consumes one van slot per unit. Other articles share 10 kg slots within ambient, chilled and household groups. This approximation ignores physical dimensions. The depot uses five illustrative Münster postcode zones. Schema 0012 adds [private address coordinates, cash settlement and matched empty-pack credits](connected-operations.md). Unlisted addresses use zone centres unless strict mode is enabled. External address verification, online payment processing, food traceability and temperature logging are outstanding. Use fictional addresses only. The order snapshot retains the address in PostgreSQL. The browser basket is in memory. An order key deduplicates retries of the same submitted basket while the page remains open.

## Warehouse verification

Run the following on the host from the repository root to print Code 39 labels for the bundled 48 products.

```bash
uv run python scripts/sku_labels.py > /tmp/lastmile-labels.html
xdg-open /tmp/lastmile-labels.html
```

Use a keyboard-mode reader configured to send the SKU followed by Enter. Wait for confirmation before scanning the next pack. Test a printed label with your device first. These internal codes identify sellable packs, not individual bottles, supplier EANs or unique serialized units. Manual entry remains possible. A repeated scan of the same physical pack can count twice if two packs are required.

Each successful POST to `/v1/depot/orders/{ref}/scan` records one unit, user, timestamp and version in PostgreSQL. Example body is `{"sku":"B01","version":2,"action":"add"}`. Use Remove one to correct an error while picking. Closing the dialog preserves counts. If the connection drops, reopen and check recorded quantities before continuing. Checkout already reserved stock, so scanning does not decrement it again. A stale version, wrong product or quantity outside the requested range returns HTTP 409. Packing requires exact counts. Existing grocery orders in picking need verification after upgrading. Already packed orders and crate-only orders remain unchanged.

### Automated browser check

Only run against a disposable test stack. Each execution adds a new test organisation and order. The setup step pipes temporary credentials directly into the browser test. The API container and browser must target the same database and service.

```bash
uv run --group browser playwright install chromium
sudo docker compose -p markt exec -T api python - --setup < scripts/picking_smoke.py | uv run --group browser python scripts/picking_smoke.py
```
