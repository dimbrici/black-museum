"""Text of the receipt email."""


def euros(cents):
    return f"{cents // 100}.{cents % 100:02d} EUR"


def receipt_body(batch_id, item_id, amount_cents, payment_id):
    return (
        f"We have sent {euros(amount_cents)} to your account.\n"
        f"Batch {batch_id}, item {item_id}, payment {payment_id}.\n"
    )
