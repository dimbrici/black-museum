"""Command line front end."""
import argparse
import sys

from . import export, reports, statements
from .models import LineItem
from .money import format_amount, parse_amount
from .service import Ledger
from .store import Store


def parse_line(text, currency):
    """`description:quantity:unit_price[:discount_pct[:tax_rate]]`"""
    parts = text.split(":")
    if not 3 <= len(parts) <= 5:
        raise ValueError(f"bad line {text!r}")
    description, quantity, price = parts[:3]
    discount = float(parts[3]) if len(parts) > 3 else 0
    tax = float(parts[4]) if len(parts) > 4 else 0
    return LineItem(description, int(quantity), parse_amount(price, currency), discount, tax)


def build_parser():
    p = argparse.ArgumentParser(prog="ledgerbook")
    p.add_argument("--db", required=True)
    sub = p.add_subparsers(dest="cmd", required=True)
    add = sub.add_parser("add")
    add.add_argument("customer")
    add.add_argument("currency")
    add.add_argument("--issued", required=True)
    add.add_argument("--due", required=True)
    add.add_argument("--line", action="append", required=True)
    pay = sub.add_parser("pay")
    pay.add_argument("number")
    pay.add_argument("amount")
    pay.add_argument("--ref", required=True)
    pay.add_argument("--date", required=True)
    sub.add_parser("export")
    st = sub.add_parser("statement")
    st.add_argument("customer")
    st.add_argument("currency")
    rep = sub.add_parser("report")
    rep.add_argument("--today", required=True)
    return p


def main(argv=None):
    """Returns the exit status: 0, or 2 for input that is refused (nothing is saved)."""
    args = build_parser().parse_args(argv)
    ledger = Ledger(Store(args.db))
    try:
        if args.cmd == "add":
            lines = [parse_line(t, args.currency) for t in args.line]
            inv = ledger.create_invoice(args.customer, args.currency, lines, args.issued, args.due)
            print(f"{inv.number} {format_amount(inv.total, inv.currency)} {inv.currency}")
        elif args.cmd == "pay":
            inv = ledger.record_payment(args.number, parse_amount(args.amount, ledger.get(args.number).currency), args.date, args.ref)
            print(f"{inv.number} balance {format_amount(inv.balance, inv.currency)} {inv.currency}")
        elif args.cmd == "export":
            sys.stdout.write(export.to_csv(ledger))
        elif args.cmd == "statement":
            print(statements.statement(ledger, args.customer, args.currency))
        else:
            print(reports.summary_text(ledger, args.today))
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
