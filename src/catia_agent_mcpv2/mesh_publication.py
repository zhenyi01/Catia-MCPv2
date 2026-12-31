"""Audited STEP-to-STL packages. Runs on the worker without accessing CATIA."""
from __future__ import annotations

import importlib
import importlib.metadata
import json
import math
import os
import struct
import tempfile
import zipfile
from collections import Counter, defaultdict
from hashlib import sha256
from pathlib import Path
from typing import Any

from catia_agent_mcpv2.backends.base import (
    BackendResult,
    PartialMutationError,
    PrePublicationError,
    UnsupportedCapabilityError,
)

MAX_SOURCE_BYTES = 50 * 1024 * 1024


def kernel() -> dict[str, Any]:
    try:
        modules: dict[str, Any] = {name: importlib.import_module("OCP." + name) for name in
                   ("STEPControl", "BRepCheck", "BRepGProp", "GProp", "Bnd", "BRepBndLib",
                    "BRepMesh", "StlAPI", "TopoDS", "TopAbs", "TopExp", "Message")}
        modules["version"] = importlib.metadata.version("cadquery-ocp")
        return modules
    except (ImportError, importlib.metadata.PackageNotFoundError) as exc:
        raise UnsupportedCapabilityError("STEP mesh publication requires the optional mesh dependency") from exc


def require(condition: bool, message: str) -> None:
    if not condition:
        raise PrePublicationError(message)


def build_mesh(source: Path, target: Path, args: dict[str, Any]) -> dict[str, Any]:
    api = kernel()
    # OCCT diagnostics must never enter MCP's JSON stdout. Only this worker uses OCCT.
    messenger = api["Message"].Message.DefaultMessenger_s()
    previous = list(messenger.Printers())
    printer = api["Message"].Message_PrinterOStream(str(target.with_suffix(".occt.log")), False)
    try:
        for item in previous:
            messenger.RemovePrinter(item)
        messenger.AddPrinter(printer)
        return _build_mesh(api, source, target, args)
    finally:
        messenger.RemovePrinter(printer)
        try:
            printer.Close()
        finally:
            for item in previous:
                messenger.AddPrinter(item)


def _build_mesh(api: dict[str, Any], source: Path, target: Path, args: dict[str, Any]) -> dict[str, Any]:
    reader = api["STEPControl"].STEPControl_Reader()
    require(reader.ReadFile(str(source)) == 1, "STEP could not be read")
    reader.SetSystemLengthUnit(1.0)
    require(reader.TransferRoots() > 0, "STEP contains no transferable roots")
    require(math.isclose(float(reader.SystemLengthUnit()), 1.0), "STEP transfer unit is not millimetres")
    shape = reader.OneShape()
    top = api["TopAbs"]
    while shape.ShapeType() in (top.TopAbs_COMPOUND, top.TopAbs_COMPSOLID):
        children = api["TopoDS"].TopoDS_Iterator(shape)
        require(bool(children.More()), "Empty STEP compound")
        child = children.Value()
        children.Next()
        require(not children.More(), "Only one solid is supported; mixed or multiple roots rejected")
        shape = child
    require(shape.ShapeType() == top.TopAbs_SOLID, "STEP must contain one solid, without free geometry")
    require(bool(api["BRepCheck"].BRepCheck_Analyzer(shape).IsValid()), "STEP B-Rep is invalid")
    explorer = api["TopExp"].TopExp_Explorer(shape, top.TopAbs_FACE)
    faces = 0
    while explorer.More():
        faces += 1
        require(faces <= 2000, "STEP exceeds the 2000-face publication limit")
        explorer.Next()
    props = api["GProp"].GProp_GProps()
    api["BRepGProp"].BRepGProp.VolumeProperties_s(shape, props)
    volume = float(props.Mass())
    require(math.isfinite(volume) and volume > 0, "STEP has no positive finite volume")
    box = api["Bnd"].Bnd_Box()
    api["BRepBndLib"].BRepBndLib.AddOptimal_s(shape, box, False, False)
    bounds = [float(v) for v in box.Get()]
    require(all(math.isfinite(v) and abs(v) <= 100000 for v in bounds), "STEP bounds exceed supported size")
    mesh = api["BRepMesh"].BRepMesh_IncrementalMesh(
        shape, args["linear_deflection_mm"], False, args["angular_deflection_rad"], False)
    require(bool(mesh.IsDone()), "OpenCascade tessellation did not finish")
    writer = api["StlAPI"].StlAPI_Writer()
    writer.ASCIIMode = False
    require(bool(writer.Write(shape, str(target))), "STL writer failed")
    return {"volume_mm3": volume, "bounds_mm": bounds, "faces": faces, "solids": 1,
            "valid_brep": True, "system_length_unit_mm": 1.0, "kernel_version": api["version"]}


def validate_mesh(path: Path, source: dict[str, Any], args: dict[str, Any]) -> dict[str, Any]:
    size = path.stat().st_size
    require(84 <= size <= 84 + 50 * args["max_triangles"], "STL is empty or exceeds triangle limit")
    raw = path.read_bytes()
    count = struct.unpack_from("<I", raw, 80)[0]
    require(0 < count <= args["max_triangles"] and size == 84 + 50 * count, "Invalid binary STL length")
    ids: dict[tuple[float, ...], int] = {}
    vertices: list[tuple[float, ...]] = []
    directed: Counter[tuple[int, int]] = Counter()
    graph: dict[int, set[int]] = defaultdict(set)
    contributions = []
    origin = [(source["bounds_mm"][i] + source["bounds_mm"][i+3]) / 2 for i in range(3)]
    for index in range(count):
        row = struct.unpack_from("<12fH", raw, 84 + 50 * index)
        require(all(math.isfinite(v) for v in row[:12]), "Nonfinite STL coordinate or normal")
        points = [tuple(row[3+3*i:6+3*i]) for i in range(3)]
        numbers = []
        for point in points:
            # Weld at 1e-6 mm, explicitly reported; no hole filling or geometry repair.
            key = tuple(round(v, 6) for v in point)
            if key not in ids:
                ids[key] = len(vertices)
                vertices.append(key)
            numbers.append(ids[key])
        require(len(set(numbers)) == 3, "Degenerate triangle after vertex welding")
        a, b, c = [[p[i] - origin[i] for i in range(3)] for p in points]
        u, v = [b[i]-a[i] for i in range(3)], [c[i]-a[i] for i in range(3)]
        cross = [u[1]*v[2]-u[2]*v[1], u[2]*v[0]-u[0]*v[2], u[0]*v[1]-u[1]*v[0]]
        require(sum(x*x for x in cross) > 1e-20, "Degenerate STL triangle")
        contributions.append((a[0]*(b[1]*c[2]-b[2]*c[1]) + a[1]*(b[2]*c[0]-b[0]*c[2]) +
                              a[2]*(b[0]*c[1]-b[1]*c[0])) / 6)
        for x, y in zip(numbers, numbers[1:] + numbers[:1], strict=True):
            directed[(x, y)] += 1
            graph[x].add(y)
            graph[y].add(x)
    require(all(n == 1 and directed[(b, a)] == 1 for (a, b), n in directed.items()),
            "STL is open, non-manifold or inconsistently wound")
    unseen = set(graph)
    stack = [unseen.pop()]
    while stack:
        for adjacent in graph[stack.pop()]:
            if adjacent in unseen:
                unseen.remove(adjacent)
                stack.append(adjacent)
    require(not unseen, "STL must have one connected boundary component")
    volume = math.fsum(contributions)
    error = abs(volume - source["volume_mm3"]) / source["volume_mm3"]
    require(volume > 0 and error <= args["max_volume_relative_error"],
            f"STL volume relative error {error:.9g} exceeds {args['max_volume_relative_error']:.9g}")
    bounds = [min(p[i] for p in vertices) for i in range(3)] + [max(p[i] for p in vertices) for i in range(3)]
    bounds_error = max(abs(a-b) for a, b in zip(bounds, source["bounds_mm"], strict=True))
    require(bounds_error <= args["max_bounds_error_mm"], f"STL bounds error {bounds_error:.9g} mm exceeds limit")
    return {"triangles": count, "volume_mm3": volume, "bounds_mm": bounds,
            "volume_relative_error": error, "max_bounds_error_mm": bounds_error,
            "boundary_components": 1, "closed_oriented_manifold": True,
            "degenerate_triangles": 0, "vertex_weld_mm": 1e-6,
            "self_intersection_verified": False, "hausdorff_distance_verified": False}


def publish(args: dict[str, Any]) -> BackendResult:
    source = Path(args["source_step_file"])
    target = Path(args["package_path"])
    published = False
    try:
        require(source.stat().st_size <= MAX_SOURCE_BYTES, "STEP source exceeds 50 MiB")
        with source.open("rb") as stream:
            snapshot = stream.read(MAX_SOURCE_BYTES + 1)
        require(len(snapshot) <= MAX_SOURCE_BYTES, "STEP source exceeds 50 MiB")
        source_hash = sha256(snapshot).hexdigest()
        require(source_hash == args["source_sha256"], "STEP source SHA-256 mismatch")
        with tempfile.TemporaryDirectory(prefix=".catia-mesh-", dir=target.parent) as temp:
            directory = Path(temp)
            step, mesh, report_path = directory/"source.step", directory/"mesh.stl", directory/"verification.json"
            step.write_bytes(snapshot)
            shape = build_mesh(step, mesh, args)
            checked = validate_mesh(mesh, shape, args)
            mesh_hash = sha256(mesh.read_bytes()).hexdigest()
            report = {"schema_version": 1, "status": "passed_scoped_mesh_checks",
                      "method": "OpenCascade mesh from explicit STEP snapshot; not CATIA native STL",
                      "source_origin_verified": False, "source_sha256": source_hash, "mesh_sha256": mesh_hash,
                      "step": shape, "mesh": checked, "parameters": {k: args[k] for k in
                      ("linear_deflection_mm", "angular_deflection_rad", "max_volume_relative_error", "max_bounds_error_mm", "max_triangles")},
                      "native_catia_document_modified": False, "native_stl_gate_passed": False}
            report_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
            archive = directory/"package.zip"
            with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as bundle:
                for file in (step, mesh, report_path):
                    bundle.write(file, file.name)
            with zipfile.ZipFile(archive) as bundle:
                require(bundle.testzip() is None and set(bundle.namelist()) == {"source.step", "mesh.stl", "verification.json"}, "Package verification failed")
                require(sha256(bundle.read("source.step")).hexdigest() == source_hash and
                        sha256(bundle.read("mesh.stl")).hexdigest() == mesh_hash and
                        json.loads(bundle.read("verification.json")) == report, "Package contents changed")
            package_hash, size = sha256(archive.read_bytes()).hexdigest(), archive.stat().st_size
            if args.get("_allow_replace", False):
                os.replace(archive, target)
            else:
                os.link(archive, target)  # Atomic no-clobber on NTFS and POSIX; never fall back to replacement.
            published = True
        return BackendResult(data={"path": str(target), "sha256": package_hash, "bytes": size, "verification": report},
            checks=["source_sha256_matched", "single_valid_step_solid", "closed_oriented_connected_mesh",
                    "volume_and_bounds_within_limits", "package_crc_and_hashes_verified", "atomic_publication"],
            warnings=["STEP_DERIVED_MESH_NOT_CATIA_NATIVE_STL", "SCOPED_MESH_CHECKS_NOT_DRAWING_CERTIFICATION"])
    except (UnsupportedCapabilityError, PrePublicationError, FileExistsError):
        raise
    except Exception as exc:
        if published:
            raise PartialMutationError("Mesh package was published but completion failed", {
                "package_path": str(target), "published": True, "retry_allowed": False,
                "partial_mutation_possible": True}) from exc
        raise PrePublicationError(f"Mesh publication stopped before target write: {exc}") from exc
