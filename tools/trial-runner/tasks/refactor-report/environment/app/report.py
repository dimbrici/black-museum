from decimal import Decimal


def summarize_sales(rows):
    totals = {}
    for row in rows:
        amount = row["amount"].strip()
        if amount == "":
            continue
        region = row["region"].strip().title()
        totals[region] = totals.get(region, Decimal(0)) + Decimal(amount)
    result = []
    for region, total in totals.items():
        result.append([region, str(total.quantize(Decimal("0.01")))])
    result.sort(key=lambda pair: (-Decimal(pair[1]), pair[0]))
    return result


def summarize_returns(rows):
    totals = {}
    for row in rows:
        region = row["region"].strip()
        amount = row["amount"].strip()
        if amount == "":
            amount = "0"
        totals[region] = totals.get(region, Decimal(0)) + Decimal(amount)
    result = []
    for region, total in totals.items():
        result.append([region, str(total.quantize(Decimal("0.01")))])
    result.sort(key=lambda pair: -Decimal(pair[1]))
    return result
