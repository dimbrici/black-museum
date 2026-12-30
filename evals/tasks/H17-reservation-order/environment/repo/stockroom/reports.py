"""Read-only summaries for the back office."""


def low_stock(inventory, threshold):
    """Skus with fewer than ``threshold`` units available to a new customer."""
    return [sku for sku, stock in inventory.store.stock_rows()
            if stock.available < threshold]


def sales(inventory):
    """``{sku: net units sold}`` — what customers bought and kept."""
    totals = {}
    for entry in inventory.store.ledger():
        if entry["kind"] == "confirm":
            totals[entry["sku"]] = totals.get(entry["sku"], 0) + entry["qty"]
    return totals


def stock_table(inventory):
    lines = [f"{'sku':<12}{'avail':>7}{'held':>7}{'sold':>7}"]
    for sku, stock in inventory.store.stock_rows():
        lines.append(f"{sku:<12}{stock.available:>7}{stock.held:>7}{stock.sold:>7}")
    return "\n".join(lines)
