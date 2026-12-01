"""Owner-approved stocktake exchange with the Expo app."""

from datetime import datetime, timezone
import json
import re
from uuid import uuid4

from beauty import product_rows
from operations import reduce_unallocated


def new_snapshot(db):
    with db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("INSERT OR IGNORE INTO store_settings VALUES ('stocktake_store',?)", (uuid4().hex,))
        store = db.execute("SELECT value FROM store_settings WHERE key='stocktake_store'").fetchone()[0]
        snapshot = uuid4().hex
        rows = [{"sku": sku, "name": name, "barcode": barcode, "expected": stock}
                for sku, name, _, _, _, barcode, _, _, _, _, stock in product_rows(db)]
        db.execute("INSERT INTO store_settings VALUES (?,?)",
                   ("stocktake_export:" + snapshot,
                    json.dumps({row["sku"]: row["expected"] for row in rows})))
    return {"kind": "pos-stocktake-catalog-v1", "store": store, "snapshot": snapshot,
            "created": datetime.now(timezone.utc).isoformat(), "products": rows}


def preview_stocktake(db, payload):
    if not isinstance(payload, dict) or payload.get("kind") != "pos-stocktake-count-v1":
        raise ValueError("Choose a stocktake counts file exported from the phone.")
    snapshot = payload.get("snapshot")
    if not isinstance(snapshot, str) or not re.fullmatch("[0-9a-f]{32}", snapshot):
        raise ValueError("This file has no valid catalog snapshot.")
    store = db.execute("SELECT value FROM store_settings WHERE key='stocktake_store'").fetchone()
    if not store or store[0] != payload.get("store"):
        raise ValueError("These counts belong to a different Desktop database.")
    key = "stocktake_export:" + snapshot
    saved = db.execute("SELECT value FROM store_settings WHERE key=?", (key,)).fetchone()
    if not saved:
        raise ValueError("This catalog snapshot has already been used or is unknown.")
    expected = json.loads(saved[0])
    entries = payload.get("counts")
    if not isinstance(entries, list) or not 1 <= len(entries) <= len(expected):
        raise ValueError("No valid counts found.")
    active = {row[0]: (row[1], row[-1]) for row in product_rows(db)}
    changes = {}
    for entry in entries:
        if not isinstance(entry, dict):
            raise ValueError("Invalid count row.")
        sku, count = entry.get("sku"), entry.get("count")
        if (not isinstance(sku, str) or sku in changes or sku not in expected
                or type(count) is not int or not 0 <= count <= 1_000_000):
            raise ValueError("Invalid or duplicate SKU count.")
        if sku not in active or active[sku][1] != expected[sku]:
            raise ValueError(f"Stock changed for {sku} after export. Export a fresh catalog and recount it.")
        changes[sku] = (active[sku][0], expected[sku], count)
    return key, changes


def apply_stocktake(db, payload):
    with db:
        db.execute("BEGIN IMMEDIATE")
        key, rows = preview_stocktake(db, payload)
        for sku, (_, before, counted) in rows.items():
            delta = counted - before
            if not delta:
                continue
            if delta < 0:
                reduce_unallocated(db, sku, before, -delta)
            db.execute("UPDATE products SET stock=? WHERE sku=?", (counted, sku))
            db.execute("INSERT INTO stock_adjustments(sku,delta,reason) VALUES (?,?,?)",
                       (sku, delta, "Approved phone stocktake"))
        db.execute("DELETE FROM store_settings WHERE key=?", (key,))
    return len(rows)
