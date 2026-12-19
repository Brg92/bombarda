# SPDX-License-Identifier: Apache-2.0
"""Seeded, resumable generation of the intents that fuzz an app (ADR-0051).

The generator is rules over domain values: no I/O, no clock and no global random state. Every
choice comes from `Seed.derive`, which is SHA-256 and so the same on every machine and Python
version. Changing the order, the derivation or the catalogue changes the sequence of a seed,
and with it the reproduction of old runs: it needs a note in ADR-0051.
"""

import hashlib
import re
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass
from typing import TypeVar

from bombarda.domain.app_metadata import AppMetadata, EntryPoint
from bombarda.domain.commands import SendIntentCommand
from bombarda.domain.errors import InvariantViolation
from bombarda.domain.intent import ComponentKind, ExtraType, ExtraValue, IntentExtra, IntentSpec
from bombarda.domain.seed import Seed
from bombarda.domain.session_config import ChaosVector

# Longest generated string, in characters. The oversized ones are ASCII, so it is also bytes.
MAX_VALUE_LENGTH = 16 * 1024
# Most items of a generated list.
MAX_LIST_ITEMS = 256

# The manifest declares no extra keys and the static mapper reads none (ADR-0051): these are the
# keys apps most often read. INT-02 is reached through them, not through analysis.
DEFAULT_EXTRA_KEYS = (
    "id",
    "name",
    "label",
    "title",
    "text",
    "url",
    "uri",
    "data",
    "type",
    "mode",
    "query",
    "message",
    "key",
    "value",
    "token",
    "android.intent.extra.TEXT",
    "android.intent.extra.SUBJECT",
    "android.intent.extra.STREAM",
)

_VIEW = "android.intent.action.VIEW"
_UNKNOWN_ACTION_PREFIX = "dev.bombarda.fuzz."
_OVERSIZED_DATA_PREFIX = "bombarda://fuzz/"
_INT_LIMIT = 2**31
_LONG_LIMIT = 2**63
_SEGMENT_LETTERS = "abcdefghijklmnopqrstuvwxyz"
_ESCAPE_ALPHABET = "%0123456789abcdefgxyz"
_EQUALS_ALPHABET = "=abc"
# Control and format characters, never NUL: a shell cannot carry it.
_CONTROL_TEXT = "\x01\x02\x07\x08\x0b\x0c\x1b[31m\r\n\t\x7f\x85\u2028\u2029\u202e\u200b\u200d\ufeff"
_MALFORMED_URIS = ("://", "http://", "a:b:c", "http://[::1", "%", ":", "///")
_HOSTILE_SEGMENTS = (
    "..",
    "a b",
    "?x=1",
    "#frag",
    "a%2Fb",
    "' OR 1=1 --",
    "<script>",
    "{}",
    "\\",
    "%00",
)
_BAD_ESCAPES = ("%", "%zz", "%E0%A4%A")
_EQUALS_SEGMENTS = ("=", "=v", "k=")
# Task, document and history flags that disturb the stack of the app. All below 2**31, as `am`
# reads the flags of an intent as a signed int.
_FLAGS = (
    ("clear_task", 0x10008000),  # NEW_TASK | CLEAR_TASK
    ("clear_top_single_top", 0x24000000),  # CLEAR_TOP | SINGLE_TOP
    ("new_document_multiple_task", 0x08080000),  # MULTIPLE_TASK | NEW_DOCUMENT
    ("no_history_exclude_from_recents", 0x40800000),  # NO_HISTORY | EXCLUDE_FROM_RECENTS
    ("all_bits", 0x7FFFFFFF),
)
_WRONG_TYPES = (
    ExtraType.INT,
    ExtraType.LONG,
    ExtraType.BOOLEAN,
    ExtraType.FLOAT,
    ExtraType.STRING_LIST,
)

# Placeholders (`{id}`) and wildcards (`*`, `.*`) of a deep link: "any text".
_WILDCARD = re.compile(r"\.\*|\*|\{[^{}]*\}")
_FIRST_SEGMENT_WILDCARD = re.compile(r"/?(?:\.\*|\*|\{[^{}]*\})")
_LINK = re.compile(r"(?P<scheme>[^:/?#]+):(?://(?P<authority>[^/?#]*))?(?P<rest>.*)", re.DOTALL)

_T = TypeVar("_T")


@dataclass(frozen=True)
class FuzzCase:
    """One generated command, with where it comes from.

    A case exists only in the generator: what the command history holds is the command.
    """

    command: SendIntentCommand
    vector: ChaosVector
    mutation: str  # the family of the catalogue of ADR-0051
    variant: str  # what the family was applied to: a key, an action, a link


class _Draw:
    """The values of a case: canonical ones in the systematic pass, drawn ones after it."""

    def __init__(self, stream: Seed | None) -> None:
        self._stream = stream
        self._counter = 0

    @property
    def canonical(self) -> bool:
        return self._stream is None

    def _next(self) -> int:
        assert self._stream is not None
        digest = hashlib.sha256(f"{self._stream.value}:{self._counter}".encode()).digest()
        self._counter += 1
        return int.from_bytes(digest[:8], "big")

    def below(self, bound: int) -> int:
        return 0 if self._stream is None else self._next() % bound

    def choice(self, options: Sequence[_T]) -> _T:
        return options[self.below(len(options))]

    def integer(self, canonical: int, low: int, high: int) -> int:
        if self._stream is None:
            return canonical
        return low + self._next() % (high - low + 1)

    def text(self, canonical: str, alphabet: str, low: int, high: int) -> str:
        if self._stream is None:
            return canonical
        length = self.integer(low, low, high)
        return "".join(alphabet[self.below(len(alphabet))] for _ in range(length))


Builder = Callable[[_Draw], IntentSpec]


@dataclass(frozen=True)
class _Plan:
    entry: EntryPoint
    mutation: str
    variant: str
    vector: ChaosVector
    build: Builder

    @property
    def tier(self) -> int:
        """0 for a case that needs no key, 1 for one per candidate key: they are the many."""
        return 1 if self.mutation.startswith("extra_") else 0

    @property
    def identity(self) -> str:
        component = self.entry.component
        return f"{component.class_name}|{component.kind.value}|{self.mutation}|{self.variant}"

    def case(self, draw: _Draw) -> FuzzCase:
        command = SendIntentCommand(self.build(draw))
        return FuzzCase(command, self.vector, self.mutation, self.variant)


def fuzz_cases(
    metadata: AppMetadata,
    seed: Seed,
    vectors: frozenset[ChaosVector],
    start: int = 0,
    extra_keys: tuple[str, ...] = DEFAULT_EXTRA_KEYS,
) -> Iterator[tuple[int, FuzzCase]]:
    """The intents that fuzz the exported components of an app, from position `start` on.

    First comes the systematic pass: each mutation of the catalogue on each eligible entry
    point, once. The cases that need no extra key come first and the many per-key ones after
    them, each group in an order fixed by the seed. Then, with no end, cases of the pass again with
    values drawn at each position. Only the cases of the enabled intent vectors are given, and
    none at all when the app has nothing to try. The same arguments give the same sequence, and
    `start=k` gives what `start=0` gives from position `k` on.
    """
    if start < 0:
        raise InvariantViolation(f"a position cannot be negative, got {start}")
    return _generate(metadata, seed, vectors, start, extra_keys)


def pass_length(
    metadata: AppMetadata,
    vectors: frozenset[ChaosVector],
    extra_keys: tuple[str, ...] = DEFAULT_EXTRA_KEYS,
) -> int:
    """How many positions the systematic pass has: the random phase starts after them."""
    return len(_plans(metadata, vectors, extra_keys))


def _generate(
    metadata: AppMetadata,
    seed: Seed,
    vectors: frozenset[ChaosVector],
    start: int,
    extra_keys: tuple[str, ...],
) -> Iterator[tuple[int, FuzzCase]]:
    pool = _plans(metadata, vectors, extra_keys)
    if not pool:
        return
    order = seed.derive("intent_fuzzing")
    systematic = sorted(
        pool, key=lambda plan: (plan.tier, order.derive(plan.identity).value, plan.identity)
    )
    position = start
    while position < len(systematic):
        yield position, systematic[position].case(_Draw(None))
        position += 1
    while True:
        draw = _Draw(seed.derive(f"intent_fuzzing:{position}"))
        yield position, pool[draw.below(len(pool))].case(draw)
        position += 1


def _plans(
    metadata: AppMetadata, vectors: frozenset[ChaosVector], extra_keys: tuple[str, ...]
) -> list[_Plan]:
    """Every case of the systematic pass for the enabled vectors, in a fixed order."""
    targets = sorted(
        (
            entry
            for entry in metadata.entry_points
            if entry.exported and entry.component.kind is not ComponentKind.PROVIDER
        ),
        key=lambda entry: (entry.component.class_name, entry.component.kind.value),
    )
    return [
        plan
        for entry in targets
        for plan in _EntryPlanner(entry, extra_keys).plans()
        if plan.vector in vectors
    ]


class _EntryPlanner:
    """The cases of the catalogue for one entry point."""

    def __init__(self, entry: EntryPoint, extra_keys: tuple[str, ...]) -> None:
        self._entry = entry
        self._keys = extra_keys
        self._component = entry.component
        # What a case that does not mutate the action sends, so an extra gets past a check on it.
        self._action = entry.actions[0] if entry.actions else None
        self._safe_target = (
            entry.permission is None and entry.component.kind is not ComponentKind.RECEIVER
        )
        self._plans: list[_Plan] = []

    def plans(self) -> list[_Plan]:
        entry = self._entry
        self._add("no_action" if entry.actions else "bare_component", "", True, self._bare)
        for declared in entry.actions:
            self._add("declared_action", declared, True, self._fixed(self._spec(declared)))
        self._add("unknown_action", "", True, self._unknown_action)
        for key in self._keys:
            self._extras(key)
        if entry.deep_links:
            for link in entry.deep_links:
                self._link(link)
        else:
            self._data()
        self._flags()
        self._add("action_oversized", "", False, self._oversized_action)
        return self._plans

    def _add(self, mutation: str, variant: str, safe: bool, build: Builder) -> None:
        vector = (
            ChaosVector.INTENT_FUZZING_SAFE
            if safe and self._safe_target
            else ChaosVector.INTENT_FUZZING_FULL
        )
        self._plans.append(_Plan(self._entry, mutation, variant, vector, build))

    def _spec(
        self,
        action: str | None,
        data: str | None = None,
        extras: tuple[IntentExtra, ...] = (),
        flags: int = 0,
    ) -> IntentSpec:
        return IntentSpec(
            action=action,
            component=self._component,
            data_uri=data,
            extras=extras,
            flags=flags,
        )

    @staticmethod
    def _fixed(intent: IntentSpec) -> Builder:
        return lambda _: intent

    def _bare(self, _: _Draw) -> IntentSpec:
        return self._spec(None)

    def _unknown_action(self, draw: _Draw) -> IntentSpec:
        name = draw.text("UNKNOWN", _SEGMENT_LETTERS, 4, 24)
        return self._spec(_UNKNOWN_ACTION_PREFIX + name)

    def _oversized_action(self, draw: _Draw) -> IntentSpec:
        return self._spec("a" * draw.integer(MAX_VALUE_LENGTH, 1024, MAX_VALUE_LENGTH))

    def _flags(self) -> None:
        for name, canonical in _FLAGS:
            self._add("flags_anomalous", name, False, self._with_flags(canonical))

    def _with_flags(self, canonical: int) -> Builder:
        return lambda draw: self._spec(
            self._action, flags=draw.integer(canonical, 0, _INT_LIMIT - 1)
        )

    def _extras(self, key: str) -> None:
        def one(extra_type: ExtraType, value: Callable[[_Draw], ExtraValue]) -> Builder:
            def build(draw: _Draw) -> IntentSpec:
                extra = IntentExtra(key, extra_type, value(draw))
                return self._spec(self._action, extras=(extra,))

            return build

        self._add("extra_null", key, True, one(ExtraType.NULL, lambda _: None))
        self._add("extra_empty_string", key, True, one(ExtraType.STRING, lambda _: ""))
        for extra_type, value in _WRONG_TYPE_VALUES:
            self._add("extra_wrong_type", f"{key}:{extra_type.value}", True, one(extra_type, value))
        self._add("extra_oversized", key, False, one(ExtraType.STRING, _oversized_text))
        self._add(
            "extra_long_list",
            f"{key}:string_list",
            False,
            one(ExtraType.STRING_LIST, _long_strings),
        )
        self._add("extra_long_list", f"{key}:int_list", False, one(ExtraType.INT_LIST, _long_ints))
        self._add("extra_control_chars", key, False, one(ExtraType.STRING, _control_text))

    def _data(self) -> None:
        """A component with no deep link gets malformed URIs: it declared nothing to follow."""
        for sample in _MALFORMED_URIS:
            self._add("data_malformed", sample, True, self._malformed(sample))
        self._add(
            "data_oversized", "", False, self._oversized_data(_OVERSIZED_DATA_PREFIX, self._action)
        )

    def _malformed(self, sample: str) -> Builder:
        return lambda draw: self._spec(
            self._action, draw.choice(_MALFORMED_URIS) if not draw.canonical else sample
        )

    def _oversized_data(self, link: str, action: str | None) -> Builder:
        room = MAX_VALUE_LENGTH - len(_fill(link, ""))

        def build(draw: _Draw) -> IntentSpec:
            padding = "A" * draw.integer(room, min(1024, room), room)
            return self._spec(action, _fill(link, padding))

        return build

    def _link(self, link: str) -> None:
        entry = self._entry
        action = _VIEW if _VIEW in entry.actions else self._action

        def segment(mutation: str, label: str, value: Callable[[_Draw], str]) -> None:
            variant = f"{link}:{label}" if label else link
            self._add(
                mutation, variant, True, lambda draw: self._spec(action, _fill(link, value(draw)))
            )

        self._add("link_as_written", link, True, self._fixed(self._spec(action, link)))
        shorter = _without_segment(link)
        if shorter is not None:
            self._add("link_missing_segment", link, True, self._fixed(self._spec(action, shorter)))
        segment("link_text_segment", "", lambda draw: draw.text("abc", _SEGMENT_LETTERS, 1, 12))
        segment("link_negative_number", "", lambda draw: str(-draw.integer(1, 1, _LONG_LIMIT)))
        segment(
            "link_overflow_number",
            "",
            lambda draw: str(draw.integer(_LONG_LIMIT, _LONG_LIMIT, 2**70)),
        )
        segment("link_empty_segment", "", lambda _: "")
        for escape in _BAD_ESCAPES:
            segment(
                "link_bad_escape",
                escape,
                lambda draw, escape=escape: draw.text(escape, _ESCAPE_ALPHABET, 1, 8),
            )
        for equals in _EQUALS_SEGMENTS:
            segment(
                "link_equals_segment",
                equals,
                lambda draw, equals=equals: draw.text(equals, _EQUALS_ALPHABET, 1, 6),
            )
        for hostile in _HOSTILE_SEGMENTS:
            segment(
                "link_hostile_segment",
                hostile,
                lambda draw, hostile=hostile: (
                    hostile if draw.canonical else draw.choice(_HOSTILE_SEGMENTS)
                ),
            )
        self._add("data_oversized", link, False, self._oversized_data(link, action))
        self._origin(link, action)

    def _origin(self, link: str, action: str | None) -> None:
        """The link with another scheme, and with another host."""
        concrete = _fill(link, "1") if _WILDCARD.search(link) else link
        parts = _LINK.fullmatch(concrete)
        if parts is None:
            return
        scheme, authority, rest = parts["scheme"], parts["authority"], parts["rest"]

        def other_scheme(draw: _Draw) -> IntentSpec:
            replaced = draw.text("bombarda-unexpected", _SEGMENT_LETTERS, 3, 12)
            tail = concrete[len(scheme) + 1 :]
            return self._spec(action, f"{replaced}:{tail}")

        self._add("link_unexpected_scheme", link, True, other_scheme)
        if authority is not None:

            def other_host(draw: _Draw) -> IntentSpec:
                host = draw.text("unexpected.invalid", _SEGMENT_LETTERS, 3, 12)
                return self._spec(action, f"{scheme}://{host}{rest}")

            self._add("link_unexpected_host", link, True, other_host)


def _wrong_int(draw: _Draw) -> ExtraValue:
    return draw.integer(7, -_INT_LIMIT, _INT_LIMIT - 1)


def _wrong_long(draw: _Draw) -> ExtraValue:
    return draw.integer(7, -_LONG_LIMIT, _LONG_LIMIT - 1)


def _wrong_boolean(draw: _Draw) -> ExtraValue:
    return draw.choice((True, False))


def _wrong_float(draw: _Draw) -> ExtraValue:
    return draw.integer(15, -(10**6), 10**6) / 10


def _short_strings(draw: _Draw) -> ExtraValue:
    if draw.canonical:
        return ("a", "b")
    return tuple(draw.text("", _SEGMENT_LETTERS, 1, 8) for _ in range(draw.integer(2, 1, 5)))


_WRONG_TYPE_VALUES: tuple[tuple[ExtraType, Callable[[_Draw], ExtraValue]], ...] = (
    (ExtraType.INT, _wrong_int),
    (ExtraType.LONG, _wrong_long),
    (ExtraType.BOOLEAN, _wrong_boolean),
    (ExtraType.FLOAT, _wrong_float),
    (ExtraType.STRING_LIST, _short_strings),
)


def _oversized_text(draw: _Draw) -> ExtraValue:
    return "A" * draw.integer(MAX_VALUE_LENGTH, 1024, MAX_VALUE_LENGTH)


def _control_text(draw: _Draw) -> ExtraValue:
    return draw.text(_CONTROL_TEXT, _CONTROL_TEXT, 1, 64)


def _long_strings(draw: _Draw) -> ExtraValue:
    count = draw.integer(MAX_LIST_ITEMS, 64, MAX_LIST_ITEMS)
    return tuple(draw.text("A", _SEGMENT_LETTERS, 1, 32) for _ in range(count))


def _long_ints(draw: _Draw) -> ExtraValue:
    count = draw.integer(MAX_LIST_ITEMS, 64, MAX_LIST_ITEMS)
    return tuple(draw.integer(index, -_INT_LIMIT, _INT_LIMIT - 1) for index in range(count))


def _fill(link: str, value: str) -> str:
    """The link with `value` where a placeholder or a wildcard is, else as a last segment."""
    if _WILDCARD.search(link):
        return _WILDCARD.sub(lambda _: value, link)
    parts = _LINK.fullmatch(link)
    if parts is not None and parts["authority"] is None and not parts["rest"]:
        return link + value  # a scheme alone
    return (link if link.endswith("/") else link + "/") + value


def _without_segment(link: str) -> str | None:
    """The link without its last path segment, or `None` when there is none to remove."""
    if _WILDCARD.search(link):
        shorter = _FIRST_SEGMENT_WILDCARD.sub("", link, count=1)
        return None if shorter == link else shorter
    parts = _LINK.fullmatch(link)
    rest = parts["rest"] if parts is not None else ""
    if rest in ("", "/") or "/" not in rest:
        return None
    return link[: link.rindex("/")]
