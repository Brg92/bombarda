# SPDX-License-Identifier: Apache-2.0
"""Custom import-linter contract: a package imports only what it is allowed to.

The built-in contracts of import-linter forbid a list of modules, so they cannot say "nothing
but": the list would have to grow with every new dependency and every new module. This contract
lists what is allowed and rejects everything else (ADR-0005, ADR-0019).

pyproject.toml registers it under [tool.importlinter] as the `allow_only` contract type.

Usage: lint-imports
"""

from __future__ import annotations

import sys
from collections.abc import Iterable
from typing import TypedDict, cast

from grimp import ImportGraph
from importlinter.application import output
from importlinter.domain import fields
from importlinter.domain.contract import Contract, ContractCheck, InvalidContractOptions


class Violation(TypedDict):
    """One import that the contract does not allow."""

    importer: str
    imported: str
    line_numbers: list[int]


def _is_within(module: str, packages: Iterable[str]) -> bool:
    return any(module == package or module.startswith(f"{package}.") for package in packages)


class AllowOnlyContract(Contract):
    """The modules of one package import only the standard library and the listed packages.

    Options:
        source_module: the package to check, with all its descendants. It may import itself.
        allowed_modules: other packages of the project it may import. Optional.
        allow_third_party: whether it may import installed libraries. Default false.

    The standard library is `sys.stdlib_module_names` of the interpreter running the check, so
    a new dependency never requires a change here. Only direct imports are checked: every module
    of the package is checked, and what an allowed package imports is for its own contract.
    Imports under `if TYPE_CHECKING:` count too. Imports made at run time through `importlib` or
    `__import__` cannot be seen.
    """

    source_module = fields.StringField()
    allowed_modules = fields.ListField(subfield=fields.StringField(), required=False)
    allow_third_party = fields.BooleanField(default=False)

    def validate(self) -> None:
        # Without external packages in the graph, every library import would go unnoticed.
        if str(self.session_options.get("include_external_packages")).lower() != "true":
            raise InvalidContractOptions(
                {"source_module": "include_external_packages must be true for this contract."}
            )

    def check(self, graph: ImportGraph, verbose: bool) -> ContractCheck:
        source = cast("str", self.source_module)
        allowed = [source, *(cast("list[str] | None", self.allowed_modules) or [])]
        third_party_allowed = cast("bool", self.allow_third_party)

        # A misspelt or renamed package must fail, not pass for want of anything to check.
        for module in allowed:
            if module not in graph.modules:
                raise ValueError(f"Module '{module}' does not exist.")

        violations: list[Violation] = []
        for importer in sorted({source, *graph.find_descendants(source)}):
            output.verbose_print(verbose, f"Checking the imports of {importer}...")
            for imported in sorted(graph.find_modules_directly_imported_by(importer)):
                if _is_within(imported, allowed):
                    continue
                # Packages outside the project are "squashed": a single node in the graph.
                if graph.is_module_squashed(imported) and (
                    third_party_allowed or imported.split(".")[0] in sys.stdlib_module_names
                ):
                    continue
                details = graph.get_import_details(importer=importer, imported=imported)
                violations.append(
                    Violation(
                        importer=importer,
                        imported=imported,
                        line_numbers=[detail["line_number"] for detail in details],
                    )
                )

        return ContractCheck(kept=not violations, metadata={"violations": violations})

    def render_broken_contract(self, check: ContractCheck) -> None:
        for violation in cast("list[Violation]", check.metadata["violations"]):
            lines = ", ".join(f"l.{number}" for number in violation["line_numbers"])
            output.print_error(
                f"{violation['importer']} is not allowed to import {violation['imported']}"
                f" ({lines})",
                bold=False,
            )
        output.new_line()
