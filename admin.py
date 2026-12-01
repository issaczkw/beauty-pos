"""Reset actions for the local test shop."""


def zero_stock(database):
    """Set all quantities to zero and record the adjustment per SKU."""
    with database:
        database.execute("BEGIN IMMEDIATE")
        database.execute("""
            INSERT INTO stock_adjustments(sku, delta, reason)
            SELECT sku, -stock, 'Admin stock reset' FROM products WHERE stock > 0
        """)
        database.execute("UPDATE lots SET remaining=0 WHERE remaining>0")
        changed = database.execute("UPDATE products SET stock = 0 WHERE stock > 0")
        return changed.rowcount


def _clear_sales(database):
    database.execute("DELETE FROM returns_log")
    database.execute("DELETE FROM lot_uses")
    database.execute("DELETE FROM shift_orders")
    database.execute("DELETE FROM drawer_events")
    database.execute("DELETE FROM shifts")
    database.execute("DELETE FROM sale_details")
    database.execute("DELETE FROM order_items")
    orders = database.execute("DELETE FROM orders").rowcount
    legacy = database.execute("DELETE FROM sales").rowcount
    return orders + legacy


def clear_sales(database):
    """Remove checkout and shift history without replaying stock changes."""
    with database:
        database.execute("BEGIN IMMEDIATE")
        return _clear_sales(database)


def delete_stock(database, sku=None):
    """Archive one SKU or the entire active catalog, preserving past sales."""
    active = """
        WHERE (? IS NULL OR sku = ?)
        AND sku NOT IN (SELECT sku FROM archived_products)
    """
    scope = (sku, sku)
    reason = "Admin deleted stock item" if sku is not None else "Admin deleted all stock"
    with database:
        database.execute("BEGIN IMMEDIATE")
        database.execute(f"""
            INSERT INTO stock_adjustments(sku, delta, reason)
            SELECT sku, -stock, ? FROM products {active} AND stock > 0
        """, (reason, *scope))
        database.execute(f"UPDATE lots SET remaining = 0 {active} AND remaining > 0", scope)
        database.execute(f"UPDATE products SET stock = 0 {active} AND stock > 0", scope)
        archived = database.execute(f"""
            INSERT INTO archived_products(sku) SELECT sku FROM products {active}
        """, scope).rowcount
        if sku is not None and archived == 0:
            raise ValueError("This stock item is no longer in the catalog.")
        return archived


def factory_reset(database):
    """Empty this shop database and suppress the automatic starter catalog."""
    with database:
        database.execute("BEGIN IMMEDIATE")
        _clear_sales(database)
        database.execute("DELETE FROM lots")
        database.execute("DELETE FROM stock_adjustments")
        database.execute("DELETE FROM product_details")
        database.execute("DELETE FROM archived_products")
        database.execute("DELETE FROM products")
        database.execute("DELETE FROM store_settings WHERE key <> 'checkout_language'")
        database.execute("INSERT INTO store_settings VALUES ('skip_demo_seed', '1')")
