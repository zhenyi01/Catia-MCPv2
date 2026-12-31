"""Typed profile tools that are not part of the immutable legacy54 contract."""

from __future__ import annotations

from typing import Any

from catia_agent_mcpv2.contracts import CommandMeta
from catia_agent_mcpv2.service import dispatch_canonical


def catia_update_product(meta: CommandMeta) -> dict[str, Any]:
    """Update and rebuild the active Product using explicit request and state context."""
    return dispatch_canonical("catia_update_product", {}, meta)


def catia_traverse_product(meta: CommandMeta | None = None) -> dict[str, Any]:
    """Return the recursive Product structure and occurrence transforms."""
    return dispatch_canonical("catia_traverse_product", {}, meta or CommandMeta())


def catia_check_interference(meta: CommandMeta) -> dict[str, Any]:
    """Compute CATIA SPA clash results between all top-level components."""
    return dispatch_canonical("catia_check_interference", {}, meta)


ASSEMBLY_WRAPPERS = [catia_update_product, catia_traverse_product, catia_check_interference]
