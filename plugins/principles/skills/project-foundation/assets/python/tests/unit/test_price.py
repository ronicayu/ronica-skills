import pytest

from shop.domain.price import total


def test_the_discount_rounds_down() -> None:
    assert total([100, 99], 50) == 99


def test_a_discount_over_100_is_refused() -> None:
    with pytest.raises(ValueError, match="not 101"):
        total([1], 101)
