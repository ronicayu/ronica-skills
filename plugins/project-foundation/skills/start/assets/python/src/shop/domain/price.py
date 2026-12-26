"""Prices in cents."""


def total(cents: list[int], discount_percent: int) -> int:
    if not 0 <= discount_percent <= 100:
        raise ValueError(f"discount must be 0 to 100, not {discount_percent}")
    return sum(cents) * (100 - discount_percent) // 100
