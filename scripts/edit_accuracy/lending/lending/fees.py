"""What a late book costs."""

FREE_DAYS = 3
PER_DAY = 0.25
MOST = 10.0


def late_days(due, returned):
    return max(0, returned - due)


def late_fee(due, returned, child=False):
    days = late_days(due, returned)
    if days <= FREE_DAYS:
        return 0.0
    fee = min((days - FREE_DAYS) * PER_DAY, MOST)
    return round(fee / 2 if child else fee, 2)
