"""Validate an evidence-backed PowerCopy contract before native instantiation."""

from __future__ import annotations

import hashlib
import json
import math
import re
from pathlib import Path
from typing import Any

FUNCTIONS = {
    "SELF_GUIDE",
    "SELF_HOOK",
    "FASTENER_BOSS",
    "STEEL_CLIP_BOSS",
    "SRS_CAP_BOSS",
    "SRS_CAP",
    "BEAD",
    "W_STRIP_GUIDE",
    "SIDE_SILL_BOSS",
}


def validate_contract(args: dict[str, Any]) -> dict[str, Any]:
    contract = json.loads(Path(args["contract_source"]).read_text(encoding="utf-8"))
    if not isinstance(contract, dict) or contract.get("status") != "native-verified":
        raise ValueError("PowerCopy contract must be native-verified")
    if (
        contract.get("template_sha256", "").lower()
        != hashlib.sha256(Path(args["template_file"]).read_bytes()).hexdigest()
    ):
        raise ValueError("PowerCopy template hash mismatch")
    for key in ("reference_name", "function"):
        if not args.get(key) or contract.get(key) != args[key]:
            raise ValueError(f"PowerCopy {key} differs from verified contract")
    if args["function"] not in FUNCTIONS:
        raise ValueError("PowerCopy function is not a supported verified function")
    inputs = contract.get("inputs")
    if not isinstance(inputs, dict) or set(inputs) != set(args["inputs"]):
        raise ValueError("PowerCopy input labels differ from verified contract")
    for name, spec in inputs.items():
        if (
            not isinstance(spec, dict)
            or not isinstance(spec.get("native_types"), list)
            or not spec["native_types"]
        ):
            raise ValueError(f"PowerCopy input {name} requires verified native_types")
        if not all(isinstance(t, str) and t for t in spec["native_types"]):
            raise ValueError("PowerCopy native_types must contain type names")
    parameters = contract.get("parameters")
    if not isinstance(parameters, dict) or not set(args.get("parameters", {})).issubset(parameters):
        raise ValueError("PowerCopy parameters must be declared in verified contract")
    for name, spec in parameters.items():
        if not isinstance(spec, dict) or not spec.get("kind") or not spec.get("source"):
            raise ValueError(f"PowerCopy parameter {name} requires kind and source")
        if spec.get("required") and name not in args.get("parameters", {}):
            raise ValueError(f"PowerCopy required parameter missing: {name}")
        if name in args.get("parameters", {}):
            value = args["parameters"][name]
            if spec["kind"] in {"length", "angle", "real", "integer"}:
                if "unit" not in spec or "minimum" not in spec or "maximum" not in spec:
                    raise ValueError(f"PowerCopy {name} requires verified unit and bounds")
                match = re.fullmatch(
                    r"\s*([+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?)\s*"
                    + re.escape(spec["unit"])
                    + r"\s*",
                    value,
                )
                if not match:
                    raise ValueError(f"PowerCopy {name} has wrong numeric value or unit")
                number = float(match[1])
                if not math.isfinite(number) or not spec["minimum"] <= number <= spec["maximum"]:
                    raise ValueError(f"PowerCopy {name} outside verified bounds")
                if spec["kind"] == "integer" and not number.is_integer():
                    raise ValueError(f"PowerCopy {name} must be integer")
            elif spec["kind"] in {"string", "boolean"}:
                if value not in spec.get("allowed_values", []):
                    raise ValueError(f"PowerCopy {name} outside verified choices")
            else:
                raise ValueError(f"PowerCopy parameter kind unsupported: {name}")
    evidence = contract.get("evidence", {})
    if not evidence.get("locator") or evidence.get("status") != "verified":
        raise ValueError("PowerCopy contract requires verified native evidence locator")
    # The service resolves evidence.file through its read-path policy first.
    if hashlib.sha256(Path(evidence["file"]).read_bytes()).hexdigest() != evidence.get("sha256", "").lower():
        raise ValueError("PowerCopy evidence hash mismatch")
    return contract
