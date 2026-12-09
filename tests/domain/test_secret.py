# SPDX-License-Identifier: Apache-2.0
"""Secret, Placeholder, TextTemplate and mask_secrets."""

import copy
import dataclasses
import pickle
from dataclasses import dataclass

import pytest
from hypothesis import assume, given
from hypothesis import strategies as st

from bombarda.domain.errors import InvariantViolation
from bombarda.domain.secret import Placeholder, Secret, TextTemplate, mask_secrets

VALUE = "s3cr3t-hunter2"

# None of these letters is in a placeholder, so a value made of them can only be found in
# the captured text. The tiny alphabet makes values overlap and contain each other.
VALUES = st.text(alphabet="xyz", min_size=1, max_size=5)


@dataclass(frozen=True)
class Holder:
    secret: Secret


def test_reveal_returns_the_value() -> None:
    assert Secret(VALUE).reveal() == VALUE


def test_secret_is_not_empty() -> None:
    assert Secret("x").reveal() == "x"
    with pytest.raises(InvariantViolation):
        Secret("")


def test_secret_never_shows_in_text() -> None:
    secret = Secret(VALUE)
    template = "{0} {0!r} {0:>20}"
    percent = "%s %r"

    shown = [
        str(secret),
        repr(secret),
        format(secret),
        format(secret, "^30"),
        f"{secret} {secret!r} {secret!s} {secret:>20}",
        template.format(secret),
        percent % (secret, secret),
        repr([secret]),
        str({Placeholder.PASSWORD: secret}),
        repr(Holder(secret)),
    ]

    for text in shown:
        assert "***" in text
        assert VALUE not in text


@given(st.text(min_size=1), st.text(alphabet="<>^0123456789sd", max_size=4))
def test_secret_text_does_not_depend_on_the_value(value: str, spec: str) -> None:
    secret = Secret(value)

    assert str(secret) == repr(secret) == format(secret, spec) == "***"


@pytest.mark.parametrize("protocol", range(pickle.HIGHEST_PROTOCOL + 1))
def test_secret_cannot_be_pickled(protocol: int) -> None:
    with pytest.raises(TypeError):
        pickle.dumps(Secret(VALUE), protocol)
    with pytest.raises(TypeError):
        pickle.dumps(Holder(Secret(VALUE)), protocol)


def test_copies_are_the_same_secret() -> None:
    secret = Secret(VALUE)

    assert copy.copy(secret) is secret
    assert copy.deepcopy(secret) is secret
    assert copy.deepcopy(Holder(secret)).secret is secret


def test_asdict_and_astuple_do_not_expose_the_value() -> None:
    holder = Holder(Secret(VALUE))

    as_dict = dataclasses.asdict(holder)
    as_tuple = dataclasses.astuple(holder)

    assert as_dict["secret"] is holder.secret
    assert VALUE not in f"{as_dict} {as_tuple}"


def test_secret_has_no_attribute_dictionary() -> None:
    assert not hasattr(Secret(VALUE), "__dict__")
    assert not dataclasses.is_dataclass(Secret)


def test_a_literal_placeholder_stays_text() -> None:
    template = TextTemplate(("{{password}}", Placeholder.PASSWORD))

    assert template.parts == ("{{password}}", Placeholder.PASSWORD)
    assert template.parts[0] != template.parts[1]


def secrets_of(username: str, password: str) -> dict[Placeholder, Secret]:
    return {Placeholder.USERNAME: Secret(username), Placeholder.PASSWORD: Secret(password)}


def test_mask_replaces_every_occurrence() -> None:
    masked = mask_secrets("ann:pw ann:pw", secrets_of("ann", "pw"))

    assert masked == "{{username}}:{{password}} {{username}}:{{password}}"


def test_mask_matches_exactly() -> None:
    assert mask_secrets("ANN a.n an", secrets_of("ann", "a?n")) == "ANN a.n an"


def test_mask_without_secrets_keeps_the_text() -> None:
    assert mask_secrets("ann", {}) == "ann"


@pytest.mark.parametrize(("username", "password"), [("ann", "annabel"), ("annabel", "ann")])
def test_mask_replaces_the_longest_value_first(username: str, password: str) -> None:
    longest = Placeholder.PASSWORD if len(password) > len(username) else Placeholder.USERNAME

    assert mask_secrets("annabel", secrets_of(username, password)) == longest.value


def test_mask_does_not_search_the_inserted_placeholders() -> None:
    masked = mask_secrets("hunter2 password", secrets_of("password", "hunter2"))

    assert masked == "{{password}} {{username}}"


def test_equal_values_take_the_first_declared_placeholder() -> None:
    secrets = {Placeholder.PASSWORD: Secret("admin"), Placeholder.USERNAME: Secret("admin")}

    assert mask_secrets("admin", secrets) == "{{username}}"


def test_overlapping_occurrences_are_replaced_once() -> None:
    assert mask_secrets("xyz", secrets_of("xy", "yz")) == "{{username}}z"


@given(st.text(alphabet="xyz ", max_size=30), VALUES, VALUES)
def test_no_value_survives_masking(text: str, username: str, password: str) -> None:
    masked = mask_secrets(text, secrets_of(username, password))

    assert username not in masked
    assert password not in masked


@given(st.lists(VALUES, min_size=2, max_size=2, unique=True))
def test_the_longer_of_two_values_is_replaced_whole(values: list[str]) -> None:
    shorter, longer = sorted(values, key=len)
    assume(len(shorter) < len(longer))

    assert mask_secrets(longer, secrets_of(shorter, longer)) == "{{password}}"


@given(st.text(max_size=30), VALUES, VALUES)
def test_text_without_the_values_is_unchanged(text: str, username: str, password: str) -> None:
    assume(username not in text and password not in text)

    assert mask_secrets(text, secrets_of(username, password)) == text
