# SPDX-License-Identifier: Apache-2.0
"""CI check: licenses of the installed dependencies are compatible with Apache-2.0.

Reads the metadata of every distribution installed in the current environment (run it after
`uv sync --locked`) and compares its license with an allowlist (ADR-0002). A package whose
license is not on the list, or cannot be determined, fails the check: either replace the
dependency, or review it and record the decision (ADR) and an entry in one of the lists below.

REVIEWED holds the licenses accepted for development-only dependencies, so the check also fails
when a package listed there is in the runtime dependency tree of Bombarda (ADR-0027).
RUNTIME_REVIEWED holds the ones accepted for runtime dependencies too (ADR-0031).

Usage: python scripts/check_licenses.py [--ignore <distribution>]...

`--ignore` skips the license check of that distribution only. It does not stop its requirements
from being followed, and it never silences a reviewed package in the runtime dependency tree.
"""

from __future__ import annotations

import re
import sys
from collections import deque
from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass
from importlib import metadata

# Installed by the `dev` dependency group (pytest requires it): this script is development
# tooling and runs after `uv sync`.
from packaging.requirements import Requirement

# The distribution built from this repository: the root of the runtime dependency tree.
PROJECT = "bombarda"

# Permissive licenses accepted by ADR-0002 (MIT, BSD, Apache-2.0, ISC, PSF), MIT-CMU (ADR-0031)
# and 0BSD, which is strictly more permissive than ISC. Lowercase SPDX identifiers. "bsd" is the
# generic BSD label used by legacy metadata that does not say how many clauses the license has.
ALLOWED = frozenset(
    {
        "mit",
        "mit-cmu",
        "bsd",
        "bsd-2-clause",
        "bsd-3-clause",
        "apache-2.0",
        "isc",
        "psf-2.0",
        "0bsd",
    }
)

# Case-by-case reviews: normalized distribution name -> the one license accepted for it. Keyed by
# license too, so a later change of license fails the check again. Only weak (file-level)
# copyleft licenses, only for development-only dependencies that are never distributed with
# Bombarda, and only after review (ADR-0027).
REVIEWED: dict[str, str] = {
    # Development dependency. MPL-2.0 applies per file and does not affect the license of the
    # code that uses the library.
    "hypothesis": "mpl-2.0",
}

# The same kind of entry for packages allowed in the runtime dependency tree (ADR-0031): used
# unmodified, installed from PyPI as their own distribution, never vendored or bundled into
# Bombarda. A name is never in both lists.
RUNTIME_REVIEWED: dict[str, str] = {
    # Required by requests. MPL-2.0 stays with the files of certifi.
    "certifi": "mpl-2.0",
}

# Legacy `License` field values and trove classifiers mapped to SPDX identifiers.
ALIASES: dict[str, str] = {
    "mit": "mit",
    "mit license": "mit",
    "bsd": "bsd",
    "bsd license": "bsd",
    "bsd-2-clause": "bsd-2-clause",
    "bsd-3-clause": "bsd-3-clause",
    "apache 2.0": "apache-2.0",
    "apache-2.0": "apache-2.0",
    "apache license 2.0": "apache-2.0",
    "apache software license": "apache-2.0",
    "isc": "isc",
    "isc license (iscl)": "isc",
    "mozilla public license 2.0 (mpl 2.0)": "mpl-2.0",
    "psf-2.0": "psf-2.0",
    "python software foundation license": "psf-2.0",
}

CLASSIFIER_PREFIX = "License :: "
MAX_LEGACY_LENGTH = 100


@dataclass(frozen=True)
class Package:
    """The license-related metadata of one installed distribution."""

    name: str
    expression: str | None = None
    classifiers: Sequence[str] = ()
    legacy: str | None = None


def normalize_name(name: str) -> str:
    """Normalize a distribution name as PEP 503 does."""
    return re.sub(r"[-_.]+", "-", name).lower()


class ExpressionError(ValueError):
    """The SPDX license expression is not supported."""


def _tokenize(expression: str) -> list[str]:
    return re.findall(r"\(|\)|[^\s()]+", expression)


def evaluate_expression(expression: str, accepts: frozenset[str]) -> bool:
    """Evaluate an SPDX expression: `OR` needs one accepted side, `AND` needs both.

    Raises ExpressionError for syntax this checker does not support, such as `WITH`.
    """
    tokens = _tokenize(expression)
    position = 0

    def peek() -> str | None:
        return tokens[position] if position < len(tokens) else None

    def advance() -> str:
        nonlocal position
        token = tokens[position]
        position += 1
        return token

    def parse_or() -> bool:
        result = parse_and()
        while (peek() or "").upper() == "OR":
            advance()
            right = parse_and()
            result = result or right
        return result

    def parse_and() -> bool:
        result = parse_atom()
        while (peek() or "").upper() == "AND":
            advance()
            right = parse_atom()
            result = result and right
        return result

    def parse_atom() -> bool:
        token = peek()
        if token is None:
            raise ExpressionError(f"unexpected end of expression: {expression!r}")
        advance()
        if token == "(":
            result = parse_or()
            if peek() != ")":
                raise ExpressionError(f"missing closing parenthesis: {expression!r}")
            advance()
            return result
        if token == ")" or token.upper() in {"AND", "OR", "WITH"}:
            raise ExpressionError(f"unexpected {token!r} in {expression!r}")
        return token.lower().rstrip("+") in accepts

    result = parse_or()
    if position != len(tokens):
        raise ExpressionError(f"unsupported syntax {tokens[position]!r} in {expression!r}")
    return result


def declared_licenses(package: Package) -> list[str]:
    """Return the license labels declared without an SPDX expression: classifiers, else legacy.

    The legacy `License` field is used only when it is a short single line; some packages put
    the whole license text there, which cannot be matched.
    """
    labels: list[str] = []
    for classifier in package.classifiers:
        if classifier.startswith(CLASSIFIER_PREFIX):
            labels.append(classifier.rsplit(" :: ", 1)[-1])
    if labels:
        return labels
    legacy = (package.legacy or "").strip()
    if legacy and "\n" not in legacy and len(legacy) <= MAX_LEGACY_LENGTH:
        return [legacy]
    return []


def check_package(package: Package) -> str | None:
    """Return the reason a package is rejected, or None when its license is accepted."""
    name = normalize_name(package.name)
    reviewed = REVIEWED.get(name) or RUNTIME_REVIEWED.get(name)
    accepts = ALLOWED | frozenset([reviewed] if reviewed else [])

    if package.expression and package.expression.strip():
        try:
            if evaluate_expression(package.expression.strip(), accepts):
                return None
        except ExpressionError as error:
            return f"cannot evaluate the license expression: {error}"
        return f"license expression not allowed: {package.expression.strip()}"

    labels = declared_licenses(package)
    if not labels:
        return "no usable license metadata"
    unknown = [label for label in labels if ALIASES.get(label.lower()) is None]
    if unknown:
        return f"unrecognized license: {', '.join(unknown)}"
    refused = [label for label in labels if ALIASES[label.lower()] not in accepts]
    if refused:
        return f"license not allowed: {', '.join(refused)}"
    return None


def check_packages(
    packages: Iterable[Package], ignore: Iterable[str] = ()
) -> list[tuple[str, str]]:
    """Return (package name, reason) for every rejected package, sorted by name."""
    ignored = {normalize_name(name) for name in ignore}
    problems = [
        (package.name, reason)
        for package in packages
        if normalize_name(package.name) not in ignored
        if (reason := check_package(package)) is not None
    ]
    return sorted(problems, key=lambda problem: normalize_name(problem[0]))


# Returns the `Requires-Dist` lines of an installed distribution, or None when it is absent.
RequirementsReader = Callable[[str], Sequence[str] | None]


class ProjectNotInstalledError(LookupError):
    """The root of the dependency tree is not installed, so the tree cannot be read."""


def _applies(requirement: Requirement, extras: Collection[str]) -> bool:
    """Whether a requirement holds here for a package that was asked for these extras."""
    marker = requirement.marker
    return marker is None or any(marker.evaluate({"extra": extra}) for extra in ("", *extras))


def runtime_chains(
    requires_of: RequirementsReader, root: str = PROJECT
) -> dict[str, tuple[str, ...]]:
    """Map every installed runtime dependency of `root` to a shortest chain that requires it.

    The chain starts at `root` and ends at the dependency, with normalized names. Requirements
    are followed transitively, skipping those whose environment marker is false for this
    interpreter and those behind an extra that the requiring package did not ask for. A required
    distribution that is not installed is skipped: the lock check covers it.
    """
    root = normalize_name(root)
    if requires_of(root) is None:
        raise ProjectNotInstalledError(f"{root} is not installed: run `uv sync --locked`")
    chains: dict[str, tuple[str, ...]] = {}
    # The extras already followed for each name: a package is read again only for new ones,
    # so cycles end.
    followed: dict[str, frozenset[str]] = {}
    queue: deque[tuple[tuple[str, ...], frozenset[str]]] = deque([((root,), frozenset())])
    while queue:
        chain, extras = queue.popleft()
        name = chain[-1]
        done = followed.get(name)
        if done is not None and extras <= done:
            continue
        requirements = requires_of(name)
        if requirements is None:
            continue
        followed[name] = extras if done is None else done | extras
        if name != root:
            chains.setdefault(name, chain)
        for line in requirements:
            requirement = Requirement(line)
            if _applies(requirement, extras):
                requested = frozenset(normalize_name(extra) for extra in requirement.extras)
                queue.append(((*chain, normalize_name(requirement.name)), requested))
    return chains


def installed_requirements(name: str) -> list[str] | None:
    """Read the requirements of a distribution installed in this environment."""
    try:
        return metadata.distribution(name).requires or []
    except metadata.PackageNotFoundError:
        return None


def check_runtime_dependencies(
    chains: Mapping[str, Sequence[str]],
) -> list[tuple[str, str]]:
    """Return (package name, reason) for every reviewed package among the runtime chains."""
    return [
        (
            name,
            f"reviewed license {REVIEWED[name]} is for development-only dependencies, but this "
            f"is a runtime dependency: {' -> '.join(chains[name])} (ADR-0027)",
        )
        for name in sorted(chains.keys() & REVIEWED.keys())
    ]


def _first(meta: metadata.PackageMetadata, field: str) -> str | None:
    values = meta.get_all(field)
    return values[0] if values else None


def installed_packages() -> list[Package]:
    """Read the license metadata of the distributions installed in this environment."""
    packages: list[Package] = []
    for distribution in metadata.distributions():
        meta = distribution.metadata
        packages.append(
            Package(
                name=meta["Name"],
                expression=_first(meta, "License-Expression"),
                classifiers=tuple(meta.get_all("Classifier") or ()),
                legacy=_first(meta, "License"),
            )
        )
    return sorted(packages, key=lambda package: normalize_name(package.name))


def main(argv: list[str]) -> int:
    arguments = argv[1:]
    ignore = [PROJECT]
    while arguments:
        if arguments[0] == "--ignore" and len(arguments) >= 2:
            ignore.append(arguments[1])
            arguments = arguments[2:]
        else:
            print(f"usage: {argv[0]} [--ignore <distribution>]...", file=sys.stderr)
            return 2
    packages = installed_packages()
    problems = check_packages(packages, ignore)
    try:
        misplaced = check_runtime_dependencies(runtime_chains(installed_requirements))
    except ProjectNotInstalledError as error:
        print(error, file=sys.stderr)
        return 1
    for name, reason in [*problems, *misplaced]:
        print(f"{name}: {reason}", file=sys.stderr)
    ignored = {normalize_name(name) for name in ignore}
    checked = sum(normalize_name(package.name) not in ignored for package in packages)
    if problems:
        print(
            f"{len(problems)} of {checked} dependencies rejected (see ADR-0002).", file=sys.stderr
        )
    if misplaced:
        print(
            f"Reviewed packages in the runtime dependency tree: {len(misplaced)} (see ADR-0027).",
            file=sys.stderr,
        )
    if problems or misplaced:
        return 1
    print(f"{checked} dependencies checked: all licenses are allowed.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
