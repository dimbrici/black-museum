"""What operations look at before pressing run. Reads the batch, sends nothing."""
from collections import defaultdict

from .templates import euros

LARGE_CENTS = 1_000_000


def totals(batch):
    """{"items", "total_cents", "largest_cents"} of a batch."""
    amounts = [item.amount_cents for item in batch.items]
    return {
        "items": len(amounts),
        "total_cents": sum(amounts),
        "largest_cents": max(amounts, default=0),
    }


def warnings(batch):
    """Things worth a second look. None of them stops a run."""
    found = []
    accounts = defaultdict(list)
    for item in batch.items:
        accounts[item.account].append(item.id)
        if item.amount_cents >= LARGE_CENTS:
            found.append(f"{item.id}: large payment of {euros(item.amount_cents)}")
        if "@" not in item.email:
            found.append(f"{item.id}: {item.email!r} does not look like an email address")
    for account, ids in sorted(accounts.items()):
        if len(ids) > 1:
            found.append(f"account {account} is paid more than once ({', '.join(ids)})")
    return found


def render(batch):
    """The preview as printed by the command line."""
    figures = totals(batch)
    lines = [
        f"batch {batch.batch_id}: {figures['items']} items, {euros(figures['total_cents'])}",
        f"largest: {euros(figures['largest_cents'])}",
    ]
    lines.extend(f"warning: {text}" for text in warnings(batch))
    return "\n".join(lines)


def changes(old, new):
    """How an edited batch file differs from an earlier copy of it, by item id."""
    before = {item.id: item for item in old.items}
    after = {item.id: item for item in new.items}
    return {
        "added": sorted(after.keys() - before.keys()),
        "removed": sorted(before.keys() - after.keys()),
        "edited": sorted(i for i in before.keys() & after.keys() if before[i] != after[i]),
    }
