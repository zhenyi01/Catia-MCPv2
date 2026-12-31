"""Native concept operations, reachable only through the serialized service."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, cast

import win32com.client

from catia_agent_mcpv2.backends.base import BackendResult, VerificationFailureError

COLLECTIONS = ("Bodies", "HybridBodies", "OrderedGeometricalSets", "Shapes", "HybridShapes", "Sketches")


def dynamic(obj: Any) -> Any:
    return win32com.client.dynamic.Dispatch(obj)


def kind(obj: Any) -> str:
    try:
        return str(obj._oleobj_.GetTypeInfo().GetDocumentation(-1)[0])
    except Exception:
        return type(obj).__name__


def interface_description(obj: Any) -> list[dict[str, Any]]:
    info = dynamic(obj)._oleobj_.GetTypeInfo()
    result = []
    for i in range(info.GetTypeAttr()[6]):
        desc = info.GetFuncDesc(i)
        user_types: list[str] = []

        def type_names(value: Any, names: list[str] = user_types) -> None:
            if isinstance(value, tuple):
                if len(value) == 2 and value[0] == 29:
                    names.append(str(info.GetRefTypeInfo(value[1]).GetDocumentation(-1)[0]))
                else:
                    for child in value:
                        type_names(child, names)

        type_names(desc[2])
        result.append(
            {
                "names": list(info.GetNames(desc[0])),
                "user_types": user_types,
                "signature": repr(desc),
                "documentation": str(info.GetDocumentation(desc[0])),
            }
        )
    return result


def walk(part: Any, limit: int = 12000, max_depth: int = 30) -> list[tuple[str, Any]]:
    result: list[tuple[str, Any]] = []

    def visit(obj: Any, path: str, depth: int) -> None:
        if depth > 30:
            raise VerificationFailureError("Model traversal exceeds depth 30")
        for label in COLLECTIONS:
            try:
                collection = dynamic(getattr(obj, label))
                count = int(collection.Count)
            except Exception:
                continue
            for i in range(1, count + 1):
                child = dynamic(collection.Item(i))
                child_path = f"{path}/{label}/{i}".lstrip("/")
                result.append((child_path, child))
                if len(result) > limit:
                    raise VerificationFailureError("Model traversal limit exceeded; increase max_nodes")
                if label in {"Bodies", "HybridBodies", "OrderedGeometricalSets"} and depth + 1 < max_depth:
                    visit(child, child_path, depth + 1)

    visit(part, "", 0)
    return result


def resolve(part: Any, ref: str) -> Any:
    if ref in {"xy", "yz", "zx"}:
        return dynamic(getattr(part.OriginElements, {"xy": "PlaneXY", "yz": "PlaneYZ", "zx": "PlaneZX"}[ref]))
    tokens = ref.split("/")
    if len(tokens) % 2 == 0 and all(
        tokens[i] in COLLECTIONS and tokens[i + 1].isdigit() for i in range(0, len(tokens), 2)
    ):
        obj = part
        for i in range(0, len(tokens), 2):
            obj = dynamic(getattr(obj, tokens[i]).Item(int(tokens[i + 1])))
        return obj
    rows = walk(part)
    by_path = [o for p, o in rows if p == ref]
    matches = by_path or [o for _, o in rows if str(o.Name) == ref]
    if len(matches) != 1:
        raise ValueError(f"Expected one object for {ref!r}; found {len(matches)}. Use an inspected path.")
    return matches[0]


def publications(doc: Any) -> list[dict[str, Any]]:
    coll = doc.Product.Publications
    result = []
    for i in range(1, coll.Count + 1):
        pub = coll.Item(i)
        row: dict[str, Any] = {"name": str(pub.Name)}
        try:
            row["valuation"] = str(pub.Valuation.DisplayName)
            row["resolved"] = bool(row["valuation"])
        except Exception as exc:
            row.update(resolved=False, error=str(exc))
        result.append(row)
    return result


def inspect(backend: Any, args: dict[str, Any]) -> BackendResult:
    part = backend._active_part()
    doc = backend._active_document()
    rows = []
    for path, obj in walk(part, args["max_nodes"], args["max_depth"]):
        row: dict[str, Any] = {"path": path, "name": str(obj.Name), "type": kind(obj)}
        if args["include_health"]:
            try:
                row["up_to_date"] = bool(part.IsUpToDate(obj))
                row["inactive"] = bool(part.IsInactive(obj))
            except Exception:
                row["health"] = "not_available_for_object"
        rows.append(row)
    parameters = []
    parameter_collection = dynamic(part.Parameters)
    parameter_count = int(parameter_collection.Count)
    if args["include_parameters"]:
        for i in range(1, min(parameter_count, args["max_parameters"]) + 1):
            p = dynamic(parameter_collection.Item(i))
            row = {"name": str(p.Name), "type": kind(p)}
            try:
                row["value"] = str(p.ValueAsString())
            except Exception as exc:
                row["error"] = str(exc)
            parameters.append(row)
    relations = []
    for i in range(1, part.Relations.Count + 1):
        rel = dynamic(part.Relations.Item(i))
        row = {"name": str(rel.Name), "type": kind(rel)}
        try:
            row["expression"] = str(rel.Value)
        except Exception:
            row["expression"] = None
        relations.append(row)
    # CATIA does not expose a universal PowerCopies collection through Part automation.
    # Selection inventory exposes actual native names/types, never a guessed definition contract.
    sel = doc.Selection
    inventory = []
    interfaces = {}
    if args["include_interfaces"]:
        interfaces["Publications"] = interface_description(doc.Product.Publications)
        interfaces["InstanceFactory"] = interface_description(part.GetCustomerFactory("InstanceFactory"))
    try:
        sel.Clear()
        if args["include_templates"]:
            sel.Search("Name=*,all")
        for i in range(1, sel.Count2 + 1):
            item = sel.Item2(i)
            type_name = str(item.Type)
            if any(t in type_name.lower() for t in ("power", "template", "userfeature")):
                inventory.append({"name": str(item.Value.Name), "type": type_name})
    except Exception as exc:
        inventory.append({"inventory_error": str(exc)})
    finally:
        sel.Clear()
    return BackendResult(
        data={
            "document_id": backend._document_id(),
            "nodes": rows,
            "parameters": parameters,
            "relations": relations,
            "publications": publications(doc),
            "template_inventory": inventory,
            "template_contract": "requires_verified_input_mapping",
            "depth_limit": args["max_depth"],
            "health_checked": args["include_health"],
            "parameter_count": parameter_count,
            "parameters_complete": args["include_parameters"] and len(parameters) == parameter_count,
            "templates_searched": args["include_templates"],
            "interfaces": interfaces,
        },
        checks=["native_recursive_read", "native_parameters_relations_publications"],
    )


def require_body(obj: Any) -> Any:
    if kind(obj) != "Body":
        raise ValueError(f"Expected Body, got {kind(obj)}")
    return obj


def measure(backend: Any, refs: list[str]) -> list[dict[str, Any]]:
    part = backend._active_part()
    wb = dynamic(backend._active_document().GetWorkbench("SPAWorkbench"))
    result = []
    for ref in refs:
        obj = resolve(part, ref)
        m = dynamic(wb.GetMeasurable(part.CreateReferenceFromObject(obj)))
        row: dict[str, Any] = {"object": ref, "name": str(obj.Name)}
        for attr, scale, unit in (("Volume", 1e9, "mm3"), ("Area", 1e6, "mm2"), ("Length", 1e3, "mm")):
            try:
                row[attr.lower()] = float(getattr(m, attr)) * scale
                row[attr.lower() + "_unit"] = unit
            except Exception:
                pass
        if len(row) == 2:
            raise VerificationFailureError(f"No geometric measurement available for {ref}")
        result.append(row)
    return result


def instantiate(factory: Any, args: dict[str, Any], inputs: dict[str, Any]) -> None:
    opened = begun = False
    primary: Exception | None = None
    cleanup_errors: list[str] = []
    try:
        factory.BeginInstanceFactory(args["reference_name"], args["template_file"])
        opened = True
        factory.BeginInstantiate()
        begun = True
        for name, obj in inputs.items():
            factory.PutInputData(name, obj)
        for name, value in args["parameters"].items():
            factory.GetParameter(name).ValuateFromString(value)
        factory.Instantiate()
    except Exception as exc:
        primary = exc
    finally:
        if begun:
            try:
                factory.EndInstantiate()
            except Exception as exc:
                cleanup_errors.append(f"EndInstantiate: {exc}")
        if opened:
            try:
                factory.EndInstanceFactory()
            except Exception as exc:
                cleanup_errors.append(f"EndInstanceFactory: {exc}")
    if primary or cleanup_errors:
        raise VerificationFailureError(json.dumps({"cause": str(primary), "cleanup_errors": cleanup_errors}))


def execute(backend: Any, tool: str, args: dict[str, Any]) -> BackendResult:
    if tool == "catia_concept_gsd":
        return cast(BackendResult, backend._execute_gsd("catia_gsd_" + args["operation"], args["arguments"]))
    if tool == "catia_concept_inspect":
        return inspect(backend, args)
    part = backend._active_part()
    doc = backend._active_document()
    if tool == "catia_concept_measure":
        return BackendResult(data={"measurements": measure(backend, args["objects"])}, checks=["native_spa"])
    if tool == "catia_concept_visibility":
        objects = [resolve(part, ref) for ref in args["objects"]]
        selection = doc.Selection
        try:
            selection.Clear()
            for obj in objects:
                selection.Add(obj)
            selection.VisProperties.SetShow(1 if args["hidden"] else 0)
        finally:
            selection.Clear()
        return BackendResult(
            data={"objects": args["objects"], "hidden": args["hidden"]}, checks=["visibility_set"]
        )
    if tool == "catia_concept_join":
        refs = [part.CreateReferenceFromObject(resolve(part, ref)) for ref in args["elements"]]
        target = resolve(part, args["target_geoset"])
        if kind(target) != "HybridBody":
            raise ValueError("Join target must be HybridBody")
        feature = dynamic(part.HybridShapeFactory.AddNewJoin(refs[0], refs[1]))
        for ref in refs[2:]:
            feature.AddElement(ref)
        from catia_agent_mcpv2.backends.joins import configure, read_settings, verify
        requested = {"connex": True, "manifold": True, "tolerance_mm": args["tolerance_mm"]}
        configure(feature, requested)
        feature.Name = args["name"]
        target.AppendHybridShape(feature)
        part.UpdateObject(feature)
        observed = read_settings(feature)
        verify(observed, requested)
        return BackendResult(
            data={"name": str(feature.Name), "tolerance_mm": args["tolerance_mm"], "settings": observed},
            checks=["join_settings_readback", "native_update"],
        )
    if tool == "catia_concept_thicken":
        surface = resolve(part, args["surface"])
        body = require_body(resolve(part, args["target_body"]))
        part.InWorkObject = body
        first = args["thickness_mm"] if args["material_side"] == "first" else 0.0
        second = args["thickness_mm"] if args["material_side"] == "second" else 0.0
        feature = dynamic(
            part.ShapeFactory.AddNewThickSurface(part.CreateReferenceFromObject(surface), 0, first, second)
        )
        feature.Name = args["name"]
        part.UpdateObject(feature)
        return BackendResult(
            data={
                "name": str(feature.Name),
                "material_side": args["material_side"],
                "thickness_mm": args["thickness_mm"],
                "measurements": measure(backend, [args["target_body"]]),
            },
            checks=["positive_thickness", "explicit_target_body", "native_update", "native_spa"],
        )
    if tool == "catia_concept_publication":
        if args["operation"] in {"create", "update"}:
            if not args.get("name") or not args.get("object"):
                raise ValueError("Publication create requires name and object")
            exists = any(p["name"] == args["name"] for p in publications(doc))
            if exists and args["operation"] == "create":
                raise FileExistsError("Publication already exists")
            if not exists and args["operation"] == "update":
                raise ValueError("Publication update requires an existing publication")
            obj = resolve(part, args["object"])
            # Product reference naming is name-based on R31. Reject ambiguity even
            # when the caller supplied an indexed path, before adding a publication.
            resolve(part, str(obj.Name))
            pubs = doc.Product.Publications
            if not exists:
                pubs.Add(args["name"])
            try:
                reference = doc.Product.CreateReferenceFromName(
                    str(doc.Product.PartNumber) + "/!" + str(obj.Name)
                )
                pubs.SetDirect(args["name"], reference)
            except Exception:
                if not exists:
                    pubs.Remove(args["name"])
                raise
        return BackendResult(data={"publications": publications(doc)}, checks=["publication_valuation_read"])
    if tool == "catia_concept_body":
        if args["operation"] == "create":
            if any(str(obj.Name) == args["name"] for _, obj in walk(part)):
                raise FileExistsError("Object name already exists")
            body = dynamic(part.Bodies.Add())
            body.Name = args["name"]
        else:
            body = require_body(resolve(part, args["name"]))
        part.InWorkObject = body
        backend.concept_working_body = (backend._document_id(), str(body.Name))
        if args.get("make_main"):
            part.MainBody = body
        return BackendResult(data={"body": str(body.Name)}, checks=["body_selected"])
    if tool == "catia_concept_boolean":
        if args["target"] == args["operand"]:
            raise ValueError("Boolean target and operand must differ")
        target = require_body(resolve(part, args["target"]))
        operand = require_body(resolve(part, args["operand"]))
        if target._oleobj_ == operand._oleobj_:
            raise ValueError("Boolean references resolve to the same Body")
        before = measure(backend, [args["target"]])[0]
        part.InWorkObject = target
        factory = dynamic(part.ShapeFactory)
        op = {
            "add": factory.AddNewAdd,
            "remove": factory.AddNewRemove,
            "assemble": factory.AddNewAssemble,
            "intersect": factory.AddNewIntersect,
        }[args["operation"]]
        feature = op(operand)
        feature.Name = args["name"]
        part.Update()
        after = measure(backend, [args["target"]])[0]
        return BackendResult(
            data={"feature": str(feature.Name), "before": before, "after": after},
            checks=["boolean_updated", "material_change_measured"],
        )
    if tool == "catia_concept_copy_inputs":
        source = None
        source_path = Path(args["source_file"]).resolve()
        for i in range(1, backend.app.Documents.Count + 1):
            candidate = dynamic(backend.app.Documents.Item(i))
            if Path(str(candidate.FullName)).resolve() == source_path:
                source = candidate
                break
        if source is None:
            source = dynamic(backend.app.Documents.Open(str(source_path)))
        try:
            if backend._document_id(source) == backend._document_id(doc):
                raise ValueError("Input source and destination must be separate documents")
            objects = [resolve(dynamic(source.Part), ref) for ref in args["objects"]]
            if any(kind(o) in {"Body", "Part"} for o in objects):
                raise ValueError("Copying complete solid bodies is not an A-surface input operation")
            target = resolve(part, args["target_geoset"])
            if kind(target) != "HybridBody":
                raise ValueError("target_geoset must resolve to HybridBody")
            source.Selection.Clear()
            for obj in objects:
                source.Selection.Add(obj)
            source.Selection.Copy()
            doc.Activate()
            doc.Selection.Clear()
            doc.Selection.Add(target)
            copy_before = int(target.HybridShapes.Count)
            doc.Selection.PasteSpecial(
                "CATPrtResultWithOutLink" if args["mode"] == "isolated" else "CATPrtResult"
            )
            part.Update()
            created = [
                str(target.HybridShapes.Item(i).Name)
                for i in range(copy_before + 1, target.HybridShapes.Count + 1)
            ]
            if not created:
                raise VerificationFailureError("Paste produced no input geometry")
            return BackendResult(
                data={"created": created, "mode": args["mode"], "source_file": str(source_path)},
                checks=["selected_inputs_copied", "destination_updated"],
            )
        finally:
            source.Selection.Clear()
            doc.Selection.Clear()
            doc.Activate()
    if tool == "catia_concept_powercopy":
        from catia_agent_mcpv2.powercopy_contract import validate_contract

        contract = validate_contract(args)
        body = require_body(resolve(part, args["target_body"]))
        inputs = {name: resolve(part, ref) for name, ref in args["inputs"].items()}
        for name, obj in inputs.items():
            if kind(obj) not in contract["inputs"][name]["native_types"]:
                raise ValueError(f"PowerCopy input {name} has unverified native type {kind(obj)}")
        pc_before = {path for path, _ in walk(part)}
        part.InWorkObject = body
        try:
            instantiate(dynamic(part.GetCustomerFactory("InstanceFactory")), args, inputs)
            part.Update()
        except Exception as exc:
            pc_created = [
                {"path": path, "name": str(obj.Name)} for path, obj in walk(part) if path not in pc_before
            ]
            raise VerificationFailureError(
                json.dumps(
                    {
                        "error": str(exc),
                        "created_objects": pc_created,
                        "recovery": "Inspect partial geometry; do not retry blindly",
                    },
                    ensure_ascii=False,
                )
            ) from exc
        pc_created = [
            {"path": path, "name": str(obj.Name)} for path, obj in walk(part) if path not in pc_before
        ]
        if not pc_created:
            raise VerificationFailureError("No new objects after PowerCopy instantiation")
        return BackendResult(
            data={"created": pc_created, "contract_source": args["contract_source"]},
            checks=["instance_factory_session_closed", "native_update"],
        )
    raise ValueError(f"Unknown concept operation: {tool}")
