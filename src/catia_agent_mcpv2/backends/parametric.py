"""Parametric operations called only by the real backend's serialized STA worker."""
from __future__ import annotations

import ast
import json
import math
from typing import Any

import pythoncom

from catia_agent_mcpv2.backends.base import BackendResult, VerificationFailureError
from catia_agent_mcpv2.parametric_contracts import (
    CONSTRAINT_ARITIES,
    CONSTRAINT_TYPES,
    DIMENSIONAL,
    ConstraintArgs,
    FormulaArgs,
    ParameterArgs,
)


def array_output(obj: Any, method: str, count: int) -> list[float]:
    # Fixed, internal method names only; never exposed as an arbitrary COM interface.
    member = obj._oleobj_.GetIDsOfNames(method)
    result = obj._oleobj_.InvokeTypes(member, 0, pythoncom.DISPATCH_METHOD,
                                    (pythoncom.VT_EMPTY, 0),
        ((pythoncom.VT_ARRAY | pythoncom.VT_VARIANT | pythoncom.VT_BYREF, 3),),
                                    tuple(0.0 for _ in range(count)))
    if result is None:
        raise RuntimeError(f"{method} returned no coordinate array")
    return [float(v) for v in result]


def put_scalar(obj: Any, member: str, value: int | float) -> None:
    """Explicit property-put avoids lazy dispatch treating inherited setters as getters."""
    dispatch = obj._oleobj_
    dispatch.Invoke(dispatch.GetIDsOfNames(member), 0, pythoncom.DISPATCH_PROPERTYPUT, 0, value)


def get_scalar(obj: Any, member: str) -> float:
    dispatch = obj._oleobj_
    return float(dispatch.Invoke(dispatch.GetIDsOfNames(member), 0, pythoncom.DISPATCH_PROPERTYGET, 1))


def resolve_ref(backend: Any, sketch: Any, spec: dict[str, Any]) -> Any:
    if spec.get("axis"):
        axis = sketch.AbsoluteAxis
        obj = getattr(axis, {"h": "HorizontalReference", "v": "VerticalReference", "origin": "Origin"}[spec["axis"]])
    else:
        obj = sketch.GeometricElements.Item(spec["element"])
        sub = spec.get("subelement", "whole")
        if sub != "whole":
            obj = getattr(obj, {"start": "StartPoint", "end": "EndPoint", "center": "CenterPoint"}[sub])
    return backend._active_part().CreateReferenceFromObject(obj)


def constraint_row(constraint: Any) -> dict[str, Any]:
    kind = int(constraint.Type)
    row: dict[str, Any] = {
        "name": str(constraint.Name), "type_code": kind,
        "type": next((k for k, v in CONSTRAINT_TYPES.items() if v == kind), f"enum_{kind}"),
        "status": int(constraint.Status), "inactive": bool(constraint.IsInactive()),
        "mode": int(constraint.Mode), "participants": [],
    }
    for i in range(1, 4):
        try:
            row["participants"].append(str(constraint.GetConstraintElement(i).DisplayName))
        except Exception:
            break
    if kind in {1, 5, 6, 14}:
        dim = constraint.Dimension
        row["dimension"] = {"name": str(dim.Name), "value": float(dim.Value),
                            "display": str(dim.ValueAsString())}
    return row


def sketch_constraint(backend: Any, arguments: dict[str, Any]) -> BackendResult:
    args = ConstraintArgs.model_validate(arguments)
    sketch, _ = backend._require_sketch()
    specs = [r.model_dump(exclude_none=True) for r in args.references] if args.references else []
    if not specs:
        i1 = args.geometry_index_1 or int(sketch.GeometricElements.Count)
        specs = [{"element": i1}]
        if args.geometry_index_2 is not None:
            specs.append({"element": args.geometry_index_2})
        elif 1 not in CONSTRAINT_ARITIES[args.type]:
            raise ValueError("relational constraint requires an explicit second reference")
    kind = args.type
    # Legacy distance on one line historically meant line length.
    if kind == "distance" and len(specs) == 1:
        kind = "length"
    if len(specs) not in CONSTRAINT_ARITIES[kind]:
        raise ValueError("incorrect constraint reference count")
    refs = [resolve_ref(backend, sketch, spec) for spec in specs]
    constraints = sketch.Constraints
    name = args.name
    if name:
        for i in range(1, constraints.Count + 1):
            if str(constraints.Item(i).Name) == name:
                raise FileExistsError(f"constraint already exists: {name}")
    method = {1: constraints.AddMonoEltCst, 2: constraints.AddBiEltCst, 3: constraints.AddTriEltCst}[len(refs)]
    c = method(CONSTRAINT_TYPES[kind], *refs)
    try:
        if name:
            c.Name = name
        if kind in DIMENSIONAL:
            c.Mode = 0 if args.mode == "driving" else 1
            if args.distance_direction is not None:
                c.DistanceDirection = args.distance_direction
            if args.value is not None:
                c.Dimension.Value = args.value
            if args.dimension_name:
                c.Dimension.Rename(args.dimension_name)
        sketch.Evaluate()
        row = constraint_row(c)
    except Exception:
        constraints.Remove(c.Name)
        raise
    row["requested_references"] = specs
    return BackendResult(data=row, checks=["r31_constraint_enum", "explicit_constraint_arity", "constraint_readback"])


def governance(parameter: Any) -> dict[str, Any] | None:
    try:
        comment = str(parameter.Comment)
        return json.loads(comment[len("MCP_PARAM:"):]) if comment.startswith("MCP_PARAM:") else None
    except (AttributeError, ValueError, TypeError):
        return None


def update_parametric_part(part: Any) -> None:
    """Explicitly solve persisted sketch constraints after a driver/formula write."""
    in_work = part.InWorkObject
    try:
        part.Update()
        for body_index in range(1, part.Bodies.Count + 1):
            sketches = part.Bodies.Item(body_index).Sketches
            for sketch_index in range(1, sketches.Count + 1):
                sketch = sketches.Item(sketch_index)
                sketch.OpenEdition()
                try:
                    sketch.Evaluate()
                finally:
                    sketch.CloseEdition()
                part.UpdateObject(sketch)
        part.Update()
    finally:
        part.InWorkObject = in_work


def create_parameter(backend: Any, arguments: dict[str, Any]) -> BackendResult:
    args = ParameterArgs.model_validate(arguments)
    part = backend._active_part()
    parameters = part.Parameters
    for i in range(1, parameters.Count + 1):
        existing = str(parameters.Item(i).Name)
        if existing == args.name or existing.rsplit("\\", 1)[-1] == args.name:
            raise FileExistsError(f"parameter already exists: {args.name}")
    if args.kind in {"length", "angle"}:
        parameter = parameters.CreateDimension(args.name, args.kind.upper(), 0.0)
        parameter.ValuateFromString(f"{args.value}{'mm' if args.kind == 'length' else 'deg'}")
    elif args.kind == "integer":
        parameter = parameters.CreateInteger(args.name, int(float(args.value)))
    elif args.kind == "boolean":
        parameter = parameters.CreateBoolean(args.name, bool(args.value))
    elif args.kind == "string":
        parameter = parameters.CreateString(args.name, str(args.value))
    else:
        parameter = parameters.CreateReal(args.name, float(args.value))
    parameter.Comment = "MCP_PARAM:" + json.dumps({"governance": args.governance, "source": args.source})
    return BackendResult(data={"name": str(parameter.Name), "value": parameter.Value,
                              "display": str(parameter.ValueAsString()), **args.model_dump()},
                         checks=["parameter_created", "unit_explicit", "source_governance_persisted"])


def relation_row(relation: Any) -> dict[str, Any]:
    return {"name": str(relation.Name), "expression": str(relation.Value),
            "active": bool(relation.Activated),
            "inputs": [str(relation.GetInParameter(i).Name) for i in range(1, relation.NbInParameters + 1)],
            "outputs": [str(relation.GetOutParameter(i).Name) for i in range(1, relation.NbOutParameters + 1)]}


def create_formula(backend: Any, arguments: dict[str, Any]) -> BackendResult:
    if backend.current_sketch is not None:
        raise ValueError("close the current sketch before creating a formula")
    args = FormulaArgs.model_validate(arguments)
    part = backend._active_part()
    relations = part.Relations
    target = part.Parameters.Item(args.target)
    authority = governance(target)
    if authority and authority.get("governance") != "derived":
        raise ValueError("a governed formula target must be classified derived")
    graph: dict[str, list[str]] = {}
    for i in range(1, relations.Count + 1):
        row = relation_row(relations.Item(i))
        if row["name"] == args.name or str(target.Name) in row["outputs"]:
            raise FileExistsError("formula name or target already has a relation")
        for output in row["outputs"]:
            graph[output] = row["inputs"]
    input_parameters = {alias: part.Parameters.Item(path) for alias, path in args.inputs.items()}
    pending = [str(p.Name) for p in input_parameters.values()]
    visited: set[str] = set()
    while pending:
        item = pending.pop()
        if item == str(target.Name):
            raise ValueError("cyclic formula dependency")
        if item not in visited:
            visited.add(item)
            pending.extend(graph.get(item, []))
    rendered = {alias: str(part.Parameters.GetNameToUseInRelation(p)) for alias, p in input_parameters.items()}
    def render(node: ast.AST) -> str:
        if isinstance(node, ast.Expression):
            return render(node.body)
        if isinstance(node, ast.Name):
            return rendered[node.id]
        if isinstance(node, ast.Constant):
            return str(node.value)
        if isinstance(node, ast.UnaryOp):
            return f"({'-' if isinstance(node.op, ast.USub) else '+'}{render(node.operand)})"
        if isinstance(node, ast.BinOp):
            op = {ast.Add: '+', ast.Sub: '-', ast.Mult: '*', ast.Div: '/'}[type(node.op)]
            return f"({render(node.left)} {op} {render(node.right)})"
        raise ValueError("invalid formula node")

    expression = render(ast.parse(args.expression, mode="eval"))
    relation = relations.CreateFormula(args.name, args.comment, target, expression)
    try:
        # Some R31 dispatch combinations create an empty relation despite success.
        if not str(relation.Value).strip():
            relation.Modify(expression)
        update_parametric_part(part)
        row = relation_row(relation)
        if not row["expression"].strip() or not row["active"] or row["outputs"] != [str(target.Name)]:
            raise VerificationFailureError("formula readback failed")
    except Exception:
        relations.Remove(args.name)
        part.Update()
        raise
    return BackendResult(data={**row, "target_value": target.Value},
                         checks=["arithmetic_only", "acyclic_dependency", "nonempty_formula_readback", "part_updated"])


def audit_parameters(backend: Any, arguments: dict[str, Any]) -> BackendResult:
    part = backend._active_part()
    rows = []
    for i in range(1, part.Parameters.Count + 1):
        p = part.Parameters.Item(i)
        meta = governance(p)
        if meta:
            rows.append({"name": str(p.Name), "value": p.Value, "display": str(p.ValueAsString()), **meta})
    relations, errors = [], []
    for i in range(1, part.Relations.Count + 1):
        r = part.Relations.Item(i)
        try:
            relations.append(relation_row(r))
        except Exception as exc:
            errors.append({"relation": str(r.Name), "error": str(exc)})
    outputs = {o for r in relations for o in r["outputs"] if r["expression"].strip() and r["active"]}
    missing = [p["name"] for p in rows if p["governance"] == "derived" and p["name"] not in outputs]
    empty = [r["name"] for r in relations if not r["expression"].strip()]
    inactive = [r["name"] for r in relations if not r["active"]]
    result = {"parameters": rows, "relations": relations, "empty_formulas": empty,
              "inactive_relations": inactive, "derived_without_formula": missing,
              "read_errors": errors, "healthy": not (empty or missing or errors or inactive)}
    if arguments.get("require_healthy") and not result["healthy"]:
        raise VerificationFailureError(json.dumps(result, ensure_ascii=False))
    return BackendResult(data=result, checks=["persisted_parameter_relation_audit"])


def sketch_geometry(sketch: Any) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    rows, errors = [], []
    for i in range(1, sketch.GeometricElements.Count + 1):
        obj = sketch.GeometricElements.Item(i)
        row: dict[str, Any] = {"index": i, "name": str(obj.Name)}
        try:
            typename = obj._oleobj_.GetTypeInfo().GetDocumentation(-1)[0]
            row["type"] = typename
            if typename == "Axis2D":
                row["construction"] = True
            else:
                row["construction"] = bool(obj.Construction)
                if typename == "Point2D":
                    row["point"] = array_output(obj, "GetCoordinates", 2)
                elif typename in {"Line2D", "Circle2D"}:
                    row["range"] = array_output(obj, "GetParamExtents", 2)
                    row["endpoints"] = array_output(obj, "GetEndPoints", 4)
                    if typename == "Circle2D":
                        row["radius"] = float(obj.Radius)
                        row["center"] = array_output(obj, "GetCenter", 2)
                        row["closed_circle"] = abs(abs(row["range"][1] - row["range"][0]) - 2 * math.pi) < 1e-7
                else:
                    errors.append({"geometry": row["name"], "error": f"unsupported audit primitive: {typename}"})
        except Exception as exc:
            errors.append({"geometry": row["name"], "error": str(exc)})
        rows.append(row)
    return rows, errors


def audit_sketch(backend: Any, arguments: dict[str, Any]) -> BackendResult:
    sketch = backend._last_sketch(arguments.get("sketch_name"))
    geometry, errors = sketch_geometry(sketch)
    constraints = []
    for i in range(1, sketch.Constraints.Count + 1):
        try:
            constraints.append(constraint_row(sketch.Constraints.Item(i)))
        except Exception as exc:
            errors.append({"constraint_index": i, "error": str(exc)})
    try:
        axes = array_output(sketch, "GetAbsoluteAxisData", 9)
        h, v = axes[3:6], axes[6:9]
        if (abs(sum(x*x for x in h)-1) > 1e-8 or abs(sum(x*x for x in v)-1) > 1e-8
                or abs(sum(x*y for x, y in zip(h, v, strict=True))) > 1e-8):
            raise VerificationFailureError("sketch axis readback is not an orthonormal frame")
    except Exception as exc:
        axes = None
        errors.append({"axis": str(exc)})
    broken = int(sketch.Constraints.BrokenConstraintsCount)
    reported_unupdated = int(sketch.Constraints.UnUpdatedConstraintsCount)
    # Retain native per-object update state separately from collection counters.
    part = backend._active_part()
    for index, row in enumerate(constraints, start=1):
        try:
            row["up_to_date"] = bool(part.IsUpToDate(sketch.Constraints.Item(index)))
        except Exception as exc:
            row["up_to_date"] = None
            errors.append({"update_state": str(exc)})
    non_ok = sum(c["status"] != 0 for c in constraints)
    unupdated = sum(c.get("up_to_date") is not True for c in constraints)
    sketch_updated = bool(part.IsUpToDate(sketch))
    warnings = []
    if reported_unupdated != unupdated:
        warnings.append("R31_COLLECTION_UPDATE_COUNTER_DISAGREES_WITH_PER_OBJECT_STATE")
    inactive = sum(c["inactive"] for c in constraints)
    fixes = sum(c["type_code"] == 0 for c in constraints)
    result = {"sketch": str(sketch.Name), "sketch_up_to_date": sketch_updated, "axis_data": axes, "geometry": geometry,
              "constraints": constraints, "broken": broken, "unupdated": unupdated,
              "collection_unupdated_reported": reported_unupdated,
              "update_audit_method": "Part.IsUpToDate for every persisted constraint and the sketch; raw collection counter retained",
              "non_ok": non_ok, "inactive": inactive, "fix_count": fixes,
              "read_errors": errors, "constraint_health_pass": not (broken or unupdated or non_ok or inactive or errors) and sketch_updated,
              "degrees_of_freedom": None,
              "acceptance_boundary": "Constraint health is not full constraint, topology or source-dimension acceptance."}
    if arguments.get("require_healthy") and not result["constraint_health_pass"]:
        raise VerificationFailureError(json.dumps(result, ensure_ascii=False))
    return BackendResult(data=result, warnings=warnings, checks=["persisted_constraint_participants_status", "per_object_update_state", "native_geometry_readback"])
