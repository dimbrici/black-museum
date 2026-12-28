"""The finance summary, built from the journal alone.

Records it understands (others are ignored):

    {"event": "paid", "item", "amount_cents", "payment_id"}   one per payment the bank made
    {"event": "receipt_sent", "item", "message_id"}           one per receipt sent
    {"event": "failed", "item"}                               the bank declined the item
    {"event": "conflict", "item"}                             the file disagrees with a payment made
"""
from .journal import journal_for


def summary(state_dir, batch_id):
    records = journal_for(state_dir, batch_id).records()
    paid = [r for r in records if r["event"] == "paid"]
    done = {r["item"] for r in paid}
    return {
        "payments": len(paid),
        "paid_cents": sum(r["amount_cents"] for r in paid),
        "receipts": sum(1 for r in records if r["event"] == "receipt_sent"),
        "failed": sorted({r["item"] for r in records if r["event"] == "failed"} - done),
        "conflicts": sorted({r["item"] for r in records if r["event"] == "conflict"}),
    }
