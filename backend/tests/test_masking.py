"""Phone masking (gameplan 8.6, ADR 0031): what counts as a number and what is left visible. The
routes that apply it are tested in test_intake.py."""

import pytest

from app.services.masking import mask_phones


@pytest.mark.parametrize(
    ("text", "masked"),
    [
        # An Indian mobile in its usual forms
        ("+91 98765 43210", "+•• ••••• •••10"),
        ("098765-43210", "••••••-•••10"),
        ("9876543210", "••••••••10"),
        ("98765 43210", "••••• •••10"),
        ("+919876543210", "+••••••••••10"),  # the extraction's contact, E.164
        # A Mumbai landline, with and without brackets
        ("022 2345 6789", "••• •••• ••89"),
        ("(022) 2345-6789", "(•••) ••••-••89"),
        # Foreign numbers
        ("+44 20 7946 0958", "+•• •• •••• ••58"),
        ("+1 415 555 2671", "+• ••• ••• ••71"),
        # A long run of digits that phonenumbers doesn't take: masked anyway
        ("ref 1234.5678.9012", "ref ••••.••••.••12"),
    ],
)
def test_a_number_keeps_only_its_last_two_digits(text, masked):
    assert mask_phones(text) == masked


def test_two_numbers_in_one_message_each_keep_their_own_last_two():
    text = "Flooding at Kurla, call 9876543210 or the society office on 022 2345 6789."
    assert mask_phones(text) == (
        "Flooding at Kurla, call ••••••••10 or the society office on ••• •••• ••89."
    )


@pytest.mark.parametrize(
    "text",
    [
        "Need 50 blankets for 20 families near Andheri station, 3 days without power",
        "Need 1500 food packets for 300 people at Dharavi, by 7 pm on 12/12/2026",
        "Building 4, flat 1203, 2 elderly people stuck",
        # PIN codes: phonenumbers' POSSIBLE took six digits as a number
        "Andheri West, Mumbai 400053",
        "Vile Parle, 400 069, near the station",
    ],
)
def test_quantities_dates_and_addresses_stay(text):
    assert mask_phones(text) == text


def test_a_number_beside_a_pin_code_is_still_masked():
    text = "Andheri West 400053, call 9876543210 or 022 2345 6789"
    assert mask_phones(text) == "Andheri West 400053, call ••••••••10 or ••• •••• ••89"


@pytest.mark.parametrize("empty", [None, ""])
def test_nothing_to_mask(empty):
    assert mask_phones(empty) == empty
