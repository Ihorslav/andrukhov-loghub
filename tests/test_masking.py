"""TC-M: маскування персональних даних (NFR-02)."""

from datetime import UTC, datetime

import pytest

from loghub.core.domain import LogRecord
from loghub.core.masking import Masker, luhn_ok


@pytest.mark.parametrize(
    "text,expected",
    [
        ("клієнт ivan.petrenko@example.com", "клієнт [EMAIL]"),
        ("тел. +380 67 123 45 67", "тел. [PHONE]"),
        ("тел. 0671234567", "тел. [PHONE]"),
        ("тел. (067) 123-45-67", "тел. [PHONE]"),
        ("картка 4111 1111 1111 1111", "картка [CARD]"),
        ("картка 5500-0000-0000-0004", "картка [CARD]"),
        ("рахунок UA213223130000026007233566001", "рахунок [IBAN]"),
    ],
)
def test_masks_pii(text, expected):
    assert Masker().mask_text(text) == expected


@pytest.mark.parametrize("text", ["order 1234567890123 created", "duration 1500 ms", "id 4111111111111112"])
def test_does_not_mask_non_pii(text):
    assert Masker().mask_text(text) == text  # номер без валідної контрольної суми Луна не маскується


def test_luhn():
    assert luhn_ok("4111111111111111") and not luhn_ok("4111111111111112")


def test_masks_attributes_and_secrets_recursively():
    m = Masker()
    r = LogRecord(
        datetime.now(UTC),
        "user a@b.ua",
        attributes={"password": "p@ss", "headers": {"Authorization": "Bearer x"}, "emails": ["c@d.com"], "n": 5},
    )
    out = m.apply(r)
    assert out.body == "user [EMAIL]"
    assert out.attributes == {
        "password": "[REDACTED]",
        "headers": {"Authorization": "[REDACTED]"},
        "emails": ["[EMAIL]"],
        "n": 5,
    }
    assert r.body == "user a@b.ua"  # вихідний запис не змінюється
    assert m.stats["email"] == 2
