"""Source-bound publication, independent geometry failures and atomic target protection."""
import json
import struct
import zipfile
from dataclasses import replace
from hashlib import sha256
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from catia_agent_mcpv2 import mesh_publication as mesh
from catia_agent_mcpv2.backends.base import PrePublicationError, UnsupportedCapabilityError
from catia_agent_mcpv2.backends.real_com import RealComBackend
from catia_agent_mcpv2.contracts import CoreCommand, ErrorCode
from catia_agent_mcpv2.mesh_contracts import MESH_TOOL, PublishStepMesh
from catia_agent_mcpv2.service import CatiaService


def args(source, target, **changes):
    return PublishStepMesh(source_step_file=str(source), source_sha256=sha256(source.read_bytes()).hexdigest(),
                           package_path=str(target), **changes).model_dump()


def meta(arguments, request="mesh-test-request", version=0):
    return {"request_id": request, "document_id": "mesh:" + arguments["source_sha256"], "expected_state_version": version}


@pytest.fixture
def step_factory(tmp_path):
    pytest.importorskip("OCP")
    from OCP.BRep import BRep_Builder
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCylinder
    from OCP.STEPControl import STEPControl_AsIs, STEPControl_Writer
    from OCP.TopoDS import TopoDS_Compound

    def write(name="cube", multiple=False, curved=False):
        shape = BRepPrimAPI_MakeCylinder(2, 5).Shape() if curved else BRepPrimAPI_MakeBox(4, 5, 6).Shape()
        if multiple:
            compound, builder = TopoDS_Compound(), BRep_Builder()
            builder.MakeCompound(compound)
            builder.Add(compound, shape)
            builder.Add(compound, BRepPrimAPI_MakeBox(1, 1, 1).Shape())
            shape = compound
        path = tmp_path / (name + ".step")
        writer = STEPControl_Writer()
        assert writer.Transfer(shape, STEPControl_AsIs) == 1 and writer.Write(str(path)) == 1
        return path
    return write


@pytest.mark.parametrize("change", [
    {"linear_deflection_mm": float("nan")}, {"linear_deflection_mm": 0},
    {"linear_deflection_mm": True}, {"max_volume_relative_error": 0.5},
    {"max_triangles": 250001}, {"native_stl": True}, {"source_sha256": "wrong"},
])
def test_strict_bounded_contract(change):
    data = dict(source_step_file="a.step", source_sha256="a"*64, package_path="b.zip")
    with pytest.raises(ValidationError):
        PublishStepMesh.model_validate({**data, **change})


def test_canonical_requires_publication_context():
    with pytest.raises(ValidationError):
        CoreCommand.model_validate({"tool": MESH_TOOL, "arguments": {}, "meta": {}})


def test_mock_rejects_and_wrong_scope_rejected(mock_service, mock_settings):
    source = mock_settings.read_roots[0]/"a.step"
    source.write_text("not read by mock")
    a = args(source, source.with_suffix(".zip"))
    wrong = {**meta(a), "document_id": "User.CATPart"}
    assert mock_service.call(MESH_TOOL, a, wrong).error_code == ErrorCode.INVALID_ARGUMENT
    assert mock_service.call(MESH_TOOL, a, meta(a)).error_code == ErrorCode.UNSUPPORTED_CAPABILITY


def test_valid_package_lineage_and_cleanup(step_factory, tmp_path):
    source = step_factory()
    a = args(source, tmp_path/"result.zip")
    original = source.read_bytes()
    result = mesh.publish(a)
    assert source.read_bytes() == original
    assert result.data["sha256"] == sha256((tmp_path/"result.zip").read_bytes()).hexdigest()
    with zipfile.ZipFile(tmp_path/"result.zip") as z:
        assert set(z.namelist()) == {"source.step", "mesh.stl", "verification.json"}
        report = json.loads(z.read("verification.json"))
        assert z.read("source.step") == original
        assert report["mesh_sha256"] == sha256(z.read("mesh.stl")).hexdigest()
        assert report["step"]["volume_mm3"] == pytest.approx(120)
        assert report["mesh"]["volume_mm3"] == pytest.approx(120)
        assert not report["native_stl_gate_passed"] and not report["source_origin_verified"]
    assert not list(tmp_path.glob(".catia-mesh-*"))


def test_hash_mismatch_preserves_target_without_loading_kernel(step_factory, tmp_path, monkeypatch):
    a = args(step_factory(), tmp_path/"existing.zip")
    (tmp_path/"existing.zip").write_bytes(b"keep")
    a["source_sha256"] = "0"*64
    monkeypatch.setattr(mesh, "kernel", lambda: pytest.fail("must reject before kernel import"))
    with pytest.raises(PrePublicationError, match="SHA-256"):
        mesh.publish(a)
    assert (tmp_path/"existing.zip").read_bytes() == b"keep"


def test_multiple_solids_rejected(step_factory, tmp_path):
    with pytest.raises(PrePublicationError, match="multiple roots"):
        mesh.publish(args(step_factory(multiple=True), tmp_path/"bad.zip"))
    assert not (tmp_path/"bad.zip").exists()
    assert not list(tmp_path.glob(".catia-mesh-*"))


def test_bad_step_does_not_pollute_stdout_and_restores_messenger(tmp_path, capfd):
    pytest.importorskip("OCP")
    from OCP.Message import Message
    messenger = Message.DefaultMessenger_s()
    previous = list(messenger.Printers())
    source = tmp_path/"broken.step"
    source.write_bytes(b"ISO-10303-21;\nBROKEN STEP;\nEND-ISO-10303-21;")
    with pytest.raises(PrePublicationError):
        mesh.publish(args(source, tmp_path/"never.zip"))
    assert list(messenger.Printers()) == previous
    assert capfd.readouterr().out == ""
    assert not (tmp_path/"never.zip").exists()


def test_quality_failure_preserves_existing_target(step_factory, tmp_path):
    target = tmp_path/"keep.zip"
    target.write_bytes(b"original")
    a = args(step_factory(curved=True), target, linear_deflection_mm=0.05,
             angular_deflection_rad=0.3, max_volume_relative_error=1e-8, overwrite=True)
    a["_allow_replace"] = True
    with pytest.raises(PrePublicationError, match="volume relative error"):
        mesh.publish(a)
    assert target.read_bytes() == b"original" and not list(tmp_path.glob(".catia-mesh-*"))


def test_target_created_during_validation_not_clobbered(step_factory, tmp_path, monkeypatch):
    target = tmp_path/"race.zip"
    original = mesh.validate_mesh
    def validate(*arguments):
        checked = original(*arguments)
        target.write_bytes(b"other writer")
        return checked
    monkeypatch.setattr(mesh, "validate_mesh", validate)
    with pytest.raises(FileExistsError):
        mesh.publish(args(step_factory(), target))
    assert target.read_bytes() == b"other writer" and not list(tmp_path.glob(".catia-mesh-*"))


def test_explicit_replacement_after_success(step_factory, tmp_path):
    target = tmp_path/"replace.zip"
    target.write_bytes(b"old")
    a = args(step_factory(), target, overwrite=True)
    a["_allow_replace"] = True
    mesh.publish(a)
    assert zipfile.is_zipfile(target)


def test_missing_dependency_explicit_failure(step_factory, tmp_path, monkeypatch):
    def missing(name):
        raise ImportError(name)
    monkeypatch.setattr(mesh.importlib, "import_module", missing)
    with pytest.raises(UnsupportedCapabilityError):
        mesh.publish(args(step_factory(), tmp_path/"missing.zip"))
    assert not (tmp_path/"missing.zip").exists()


def test_inverted_and_nonfinite_mesh_rejected(step_factory, tmp_path):
    a = args(step_factory(), tmp_path/"unused.zip")
    target = tmp_path/"cube.stl"
    shape = mesh.build_mesh(tmp_path/"cube.step", target, a)
    raw = bytearray(target.read_bytes())
    for offset in range(84, len(raw), 50):
        raw[offset+24:offset+36], raw[offset+36:offset+48] = raw[offset+36:offset+48], raw[offset+24:offset+36]
    target.write_bytes(raw)
    with pytest.raises(PrePublicationError, match="volume relative error"):
        mesh.validate_mesh(target, shape, a)
    struct.pack_into("<f", raw, 96, float("nan"))
    target.write_bytes(raw)
    with pytest.raises(PrePublicationError, match="Nonfinite"):
        mesh.validate_mesh(target, shape, a)


def test_real_route_does_not_touch_catia(monkeypatch):
    monkeypatch.setattr(mesh, "publish", lambda a: a)
    assert RealComBackend.execute(SimpleNamespace(), MESH_TOOL, {"sentinel": 1}) == {"sentinel": 1}


def test_publication_failure_does_not_bump_state_or_touch_target(mock_settings, monkeypatch):
    # Run the actual real dispatcher on the STA worker, with no CATIA application.
    settings = replace(mock_settings, backend="real", operation_timeout_sec=10)
    source = settings.read_roots[0]/"bad.step"
    source.write_text("corrupt source")
    a = args(source, source.with_suffix(".zip"))
    a["source_sha256"] = "0"*64
    with_service = CatiaService(settings)
    try:
        result = with_service.call(MESH_TOOL, a, meta(a))
        assert result.error_code == ErrorCode.VERIFICATION_FAILED and result.state_version == 0
        assert not result.data["partial_mutation_possible"]
        assert not source.with_suffix(".zip").exists()
    finally:
        with_service.close()


def test_source_and_target_path_policy(mock_settings):
    service = CatiaService(replace(mock_settings, backend="real"))
    source = mock_settings.read_roots[0]/"a.step"
    source.write_text("placeholder")
    a = args(source, mock_settings.runtime_root.parent/"outside.zip")
    try:
        result = service.call(MESH_TOOL, a, meta(a))
        assert result.error_code == ErrorCode.PATH_DENIED
        a["package_path"] = str(source.with_suffix(".zip"))
        a["source_step_file"] = str(mock_settings.runtime_root.parent/"outside.step")
        result = service.call(MESH_TOOL, a, meta(a, request="mesh-outside-source"))
        assert result.error_code == ErrorCode.PATH_DENIED
    finally:
        service.close()
