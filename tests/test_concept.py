from __future__ import annotations

from types import SimpleNamespace
from uuid import uuid4

import pytest
from pydantic import ValidationError

from catia_agent_mcpv2.backends import concept
from catia_agent_mcpv2.backends.base import VerificationFailureError
from catia_agent_mcpv2.concept_contracts import CONCEPT_MODELS, PowerCopyArgs, is_mutation
from catia_agent_mcpv2.service import CatiaService


def test_measure_unwraps_generated_com_interfaces_and_converts_units(monkeypatch):
    class Wrapped:
        def __init__(self, native):
            self.native = native
    measured = Wrapped(SimpleNamespace(Area=0.0002))
    workbench = Wrapped(SimpleNamespace(GetMeasurable=lambda ref: measured))
    obj = SimpleNamespace(Name="Surface")
    part = SimpleNamespace(CreateReferenceFromObject=lambda obj: obj)
    backend = SimpleNamespace(_active_part=lambda: part,
                              _active_document=lambda: SimpleNamespace(GetWorkbench=lambda name: workbench))
    monkeypatch.setattr(concept, "resolve", lambda part, ref: obj)
    monkeypatch.setattr(concept, "dynamic", lambda obj: obj.native)
    result = concept.measure(backend, ["Surface"])
    assert result == [{"object": "Surface", "name": "Surface", "area": 200.0, "area_unit": "mm2"}]


def test_closed_contracts_and_read_classification():
    assert not is_mutation("catia_concept_inspect", {})
    assert not is_mutation("catia_concept_publication", {"operation": "list"})
    assert is_mutation("catia_concept_publication", {"operation": "create"})
    with pytest.raises(ValidationError):
        CONCEPT_MODELS["catia_concept_body"](operation="execute", name="x")
    with pytest.raises(ValidationError):
        PowerCopyArgs(template_file="x", reference_name="x", inputs={}, target_body="x", contract_source="x")
    with pytest.raises(ValidationError):
        CONCEPT_MODELS["catia_concept_inspect"](python="import os")


def test_dry_run_requires_context_and_checks_source_path(mock_settings, tmp_path):
    service = CatiaService(mock_settings)
    try:
        args = {"operation": "create", "name": "B"}
        assert not service.call("catia_concept_body", args, {"dry_run": True}).success
        meta = {
            "request_id": str(uuid4()),
            "document_id": "Part1.CATPart",
            "expected_state_version": 0,
            "dry_run": True,
        }
        assert service.call("catia_concept_body", args, meta).success
        missing = {
            "source_file": str(tmp_path / "missing.CATPart"),
            "objects": ["Surface.1"],
            "target_geoset": "IN",
        }
        assert service.call("catia_concept_copy_inputs", missing, meta).error_code.value == "PATH_DENIED"
        assert not (tmp_path / "missing.CATPart").exists()
    finally:
        service.close()


def test_resolver_rejects_duplicate_name_and_missing_reference(monkeypatch):
    a = SimpleNamespace(Name="A")
    b = SimpleNamespace(Name="A")
    monkeypatch.setattr(concept, "walk", lambda part: [("Bodies/1", a), ("Bodies/2", b)])
    monkeypatch.setattr(concept, "dynamic", lambda obj: obj)
    part = SimpleNamespace(Bodies=SimpleNamespace(Item=lambda index: [a, b][index - 1]))
    assert concept.resolve(part, "Bodies/2") is b
    for name in ("A", "missing"):
        with pytest.raises(ValueError, match="Expected one object"):
            concept.resolve(None, name)


@pytest.mark.parametrize(
    "failure",
    [
        "BeginInstanceFactory",
        "BeginInstantiate",
        "PutInputData",
        "GetParameter",
        "Instantiate",
        "EndInstantiate",
        "EndInstanceFactory",
        None,
    ],
)
def test_powercopy_closes_sessions_on_every_failure(failure):
    calls = []

    def method(name):
        def call(*args):
            calls.append(name)
            if failure == name:
                raise RuntimeError(name)
            return SimpleNamespace(ValuateFromString=lambda value: calls.append("ValuateFromString"))

        return call

    factory = SimpleNamespace(
        **{
            name: method(name)
            for name in [
                "BeginInstanceFactory",
                "BeginInstantiate",
                "PutInputData",
                "GetParameter",
                "Instantiate",
                "EndInstantiate",
                "EndInstanceFactory",
            ]
        }
    )
    args = {"reference_name": "PC", "template_file": "reference.CATPart", "parameters": {"Height": "4mm"}}
    if failure:
        with pytest.raises(VerificationFailureError):
            concept.instantiate(factory, args, {"Input": "object"})
    else:
        concept.instantiate(factory, args, {"Input": "object"})
    if failure != "BeginInstanceFactory":
        assert "EndInstanceFactory" in calls
    if failure not in {"BeginInstanceFactory", "BeginInstantiate"}:
        assert "EndInstantiate" in calls


def test_wrong_document_and_protected_document_rejected_before_mutation(mock_settings):
    from dataclasses import replace

    from catia_agent_mcpv2.backends.base import ProtectedDocumentError
    from catia_agent_mcpv2.backends.real_com import RealComBackend

    backend = RealComBackend(replace(mock_settings, protected_documents=("protected.catpart",)))
    backend._ensure_connected = lambda: None
    backend._document_id = lambda: "Actual.CATPart"
    with pytest.raises(ProtectedDocumentError, match="differs"):
        backend.execute(
            "catia_concept_body",
            {"operation": "create", "name": "B", "_expected_document_id": "Other.CATPart"},
        )
    backend._active_document = lambda: SimpleNamespace(Name="Protected.CATPart")
    with pytest.raises(ProtectedDocumentError, match="protected"):
        backend.execute(
            "catia_concept_body",
            {"operation": "create", "name": "B", "_expected_document_id": "Actual.CATPart"},
        )


@pytest.mark.parametrize(
    "arguments",
    [
        {"surface": "S", "offset": "bad"},
        {"surface": "S", "offset": float("nan")},
        {"surface": "S", "offset": 1, "python": "bad"},
    ],
)
def test_gsd_closed_adapter_rejects_bad_geometry_arguments(arguments):
    with pytest.raises(ValidationError):
        CONCEPT_MODELS["catia_concept_gsd"](operation="offset_surface", arguments=arguments)


@pytest.mark.parametrize(
    "case",
    [
        "missing_function",
        "unknown_parameter",
        "negative_radius",
        "wrong_unit",
        "missing_input_type",
        "template_hash",
    ],
)
def test_powercopy_contract_rejects_unverified_bindings(tmp_path, case):
    import hashlib
    import json

    from catia_agent_mcpv2.powercopy_contract import validate_contract

    template = tmp_path / "template.CATPart"
    template.write_bytes(b"offline-test-fixture-only")
    native_evidence = tmp_path / "native.json"
    native_evidence.write_text("{}", encoding="utf-8")
    contract = {
        "status": "native-verified",
        "reference_name": "Test",
        "function": "FASTENER_BOSS",
        "template_sha256": hashlib.sha256(template.read_bytes()).hexdigest(),
        "inputs": {"Anchor": {"native_types": ["HybridShapePointExplicit"]}},
        "parameters": {
            "Radius": {
                "kind": "length",
                "unit": "mm",
                "minimum": 1,
                "maximum": 10,
                "source": "test",
                "required": True,
            }
        },
        "evidence": {
            "file": str(native_evidence),
            "sha256": hashlib.sha256(native_evidence.read_bytes()).hexdigest(),
            "status": "verified",
            "locator": "test fixture only",
        },
    }
    path = tmp_path / "contract.json"
    args = {
        "template_file": str(template),
        "reference_name": "Test",
        "function": "FASTENER_BOSS",
        "inputs": {"Anchor": "P"},
        "parameters": {"Radius": "3mm"},
        "contract_source": str(path),
    }
    path.write_text(json.dumps(contract), encoding="utf-8")
    assert validate_contract(args)["function"] == "FASTENER_BOSS"
    if case == "missing_function":
        del args["function"]
        del contract["function"]
    elif case == "unknown_parameter":
        args["parameters"]["Unknown"] = "1mm"
    elif case == "negative_radius":
        args["parameters"]["Radius"] = "-999mm"
    elif case == "wrong_unit":
        args["parameters"]["Radius"] = "3deg"
    elif case == "missing_input_type":
        contract["inputs"]["Anchor"] = {}
    elif case == "template_hash":
        contract["template_sha256"] = "0" * 64
    path.write_text(json.dumps(contract), encoding="utf-8")
    with pytest.raises(ValueError):
        validate_contract(args)


def test_powercopy_checks_native_input_type_before_opening_factory(monkeypatch):
    from catia_agent_mcpv2 import powercopy_contract

    calls = []
    body = SimpleNamespace(Name="B")
    wrong = SimpleNamespace(Name="Plane")
    backend = SimpleNamespace(_active_part=lambda: None, _active_document=lambda: None)
    monkeypatch.setattr(
        powercopy_contract,
        "validate_contract",
        lambda args: {"inputs": {"Anchor": {"native_types": ["HybridShapePointExplicit"]}}},
    )
    monkeypatch.setattr(concept, "resolve", lambda part, ref: body if ref == "B" else wrong)
    monkeypatch.setattr(concept, "require_body", lambda obj: obj)
    monkeypatch.setattr(concept, "kind", lambda obj: "HybridShapePlaneExplicit")
    monkeypatch.setattr(concept, "instantiate", lambda *args: calls.append(args))
    with pytest.raises(ValueError, match="unverified native type"):
        concept.execute(
            backend, "catia_concept_powercopy", {"target_body": "B", "inputs": {"Anchor": "Plane"}}
        )
    assert not calls
