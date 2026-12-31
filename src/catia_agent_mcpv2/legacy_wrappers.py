"""Generated legacy54 wrappers. Regenerate from contracts/legacy54.json."""

from __future__ import annotations

from typing import Any

from catia_agent_mcpv2.service import dispatch_legacy


def catia_connect() -> dict[str, Any]:
    """Connect to CATIA V5. Attaches to a running instance or launches a new one. Must be called before any other CATIA tool."""
    return dispatch_legacy("catia_connect", {})


def catia_disconnect() -> dict[str, Any]:
    """Disconnect from CATIA V5 (does not close CATIA)."""
    return dispatch_legacy("catia_disconnect", {})


def catia_new_part(name: str | None = None) -> dict[str, Any]:
    """Create a new empty Part document in CATIA V5. A Part is used for single-body 3D modeling (sketches + features)."""
    return dispatch_legacy("catia_new_part", {"name": name})


def catia_new_product(name: str | None = None) -> dict[str, Any]:
    """Create a new empty Product (assembly) document in CATIA V5. A Product is used to assemble multiple Parts together."""
    return dispatch_legacy("catia_new_product", {"name": name})


def catia_open_document(file_path: str) -> dict[str, Any]:
    """Open an existing CATIA document from a file path (.CATPart, .CATProduct, .CATDrawing)."""
    return dispatch_legacy("catia_open_document", {"file_path": file_path})


def catia_save_document(file_path: str | None = None) -> dict[str, Any]:
    """Save the active CATIA document. Optionally save to a new path (Save As)."""
    return dispatch_legacy("catia_save_document", {"file_path": file_path})


def catia_close_document(save: bool | None = False) -> dict[str, Any]:
    """Close the active CATIA document."""
    return dispatch_legacy("catia_close_document", {"save": save})


def catia_list_documents() -> dict[str, Any]:
    """List all open documents in CATIA V5 with their types and paths."""
    return dispatch_legacy("catia_list_documents", {})


def catia_get_active_document_info() -> dict[str, Any]:
    """Get detailed info about the active CATIA document: name, type, path, part bodies, features, etc."""
    return dispatch_legacy("catia_get_active_document_info", {})


def catia_create_sketch(plane: str | None = "xy") -> dict[str, Any]:
    """Create a new 2D sketch on a reference plane (xy, yz, or zx). The sketch is opened for editing. You must close it with catia_close_sketch before creating 3D features."""
    return dispatch_legacy("catia_create_sketch", {"plane": plane})


def catia_close_sketch() -> dict[str, Any]:
    """Close the active sketch and return to Part Design. Must be called after finishing sketch geometry before applying 3D features."""
    return dispatch_legacy("catia_close_sketch", {})


def catia_sketch_line(x1: float, y1: float, x2: float, y2: float) -> dict[str, Any]:
    """Draw a line in the active sketch from (x1, y1) to (x2, y2). Coordinates in mm."""
    return dispatch_legacy("catia_sketch_line", {"x1": x1, "y1": y1, "x2": x2, "y2": y2})


def catia_sketch_rectangle(x1: float, y1: float, x2: float, y2: float) -> dict[str, Any]:
    """Draw a rectangle in the active sketch defined by two opposite corners. Creates 4 lines forming a closed profile. Coordinates in mm."""
    return dispatch_legacy("catia_sketch_rectangle", {"x1": x1, "y1": y1, "x2": x2, "y2": y2})


def catia_sketch_centered_rectangle(
    width: float, height: float, cx: float | None = 0, cy: float | None = 0
) -> dict[str, Any]:
    """Draw a rectangle centered at (cx, cy) with given width and height. Coordinates and dimensions in mm."""
    return dispatch_legacy(
        "catia_sketch_centered_rectangle", {"width": width, "height": height, "cx": cx, "cy": cy}
    )


def catia_sketch_circle(radius: float, cx: float | None = 0, cy: float | None = 0) -> dict[str, Any]:
    """Draw a circle in the active sketch. Coordinates and radius in mm."""
    return dispatch_legacy("catia_sketch_circle", {"radius": radius, "cx": cx, "cy": cy})


def catia_sketch_arc(
    cx: float, cy: float, radius: float, start_angle: float, end_angle: float
) -> dict[str, Any]:
    """Draw a circular arc defined by center, radius, and start/end angles (degrees). Angles are measured counter-clockwise from the positive X axis."""
    return dispatch_legacy(
        "catia_sketch_arc",
        {"cx": cx, "cy": cy, "radius": radius, "start_angle": start_angle, "end_angle": end_angle},
    )


def catia_sketch_spline(points: list[Any], closed: bool | None = False) -> dict[str, Any]:
    """Draw a spline through a list of control points. Each point is [x, y] in mm."""
    return dispatch_legacy("catia_sketch_spline", {"points": points, "closed": closed})


def catia_sketch_point(x: float, y: float) -> dict[str, Any]:
    """Create a point in the active sketch. Coordinates in mm."""
    return dispatch_legacy("catia_sketch_point", {"x": x, "y": y})


def catia_sketch_constraint(
    type: str,
    value: float | None = None,
    geometry_index_1: int | None = None,
    geometry_index_2: int | None = None,
) -> dict[str, Any]:
    """Add a dimensional constraint to the active sketch. Supported types: distance, radius, angle, coincidence, tangent, perpendicular, parallel, horizontal, vertical, fix."""
    return dispatch_legacy(
        "catia_sketch_constraint",
        {
            "type": type,
            "value": value,
            "geometry_index_1": geometry_index_1,
            "geometry_index_2": geometry_index_2,
        },
    )


def catia_sketch_get_geometry() -> dict[str, Any]:
    """List all geometry elements in the active sketch with their indices and types."""
    return dispatch_legacy("catia_sketch_get_geometry", {})


def catia_pad(
    height: float,
    direction: str | None = "normal",
    symmetric: bool | None = False,
    sketch_name: str | None = None,
) -> dict[str, Any]:
    """Create a Pad (extrusion) from the last sketch. Extrudes a 2D profile into a 3D solid along the normal to the sketch plane."""
    return dispatch_legacy(
        "catia_pad",
        {"height": height, "direction": direction, "symmetric": symmetric, "sketch_name": sketch_name},
    )


def catia_pocket(
    depth: float, direction: str | None = "normal", sketch_name: str | None = None
) -> dict[str, Any]:
    """Create a Pocket (cut extrusion) from the last sketch. Removes material by extruding a 2D profile inward."""
    return dispatch_legacy(
        "catia_pocket", {"depth": depth, "direction": direction, "sketch_name": sketch_name}
    )


def catia_shaft(angle: float | None = 360, sketch_name: str | None = None) -> dict[str, Any]:
    """Create a Shaft (revolution) from the last sketch. Revolves a 2D profile around an axis to create a solid of revolution. The sketch must contain a line to use as the revolution axis."""
    return dispatch_legacy("catia_shaft", {"angle": angle, "sketch_name": sketch_name})


def catia_groove(angle: float | None = 360, sketch_name: str | None = None) -> dict[str, Any]:
    """Create a Groove (revolution cut). Removes material by revolving a 2D profile around an axis."""
    return dispatch_legacy("catia_groove", {"angle": angle, "sketch_name": sketch_name})


def catia_fillet(radius: float, edge_name: str | None = None) -> dict[str, Any]:
    """Add a fillet (rounded edge) to one or more edges of the current solid. Specify the radius and the edge names or feature to fillet."""
    return dispatch_legacy("catia_fillet", {"radius": radius, "edge_name": edge_name})


def catia_chamfer(length: float, angle: float | None = 45, edge_name: str | None = None) -> dict[str, Any]:
    """Add a chamfer (beveled edge) to an edge of the current solid."""
    return dispatch_legacy("catia_chamfer", {"length": length, "angle": angle, "edge_name": edge_name})


def catia_hole(
    diameter: float,
    depth: float,
    type: str | None = "simple",
    threaded: bool | None = False,
    sketch_name: str | None = None,
) -> dict[str, Any]:
    """Create a Hole feature at a point in the active sketch. Supports simple, tapered, counterbored, and countersunk holes."""
    return dispatch_legacy(
        "catia_hole",
        {
            "diameter": diameter,
            "depth": depth,
            "type": type,
            "threaded": threaded,
            "sketch_name": sketch_name,
        },
    )


def catia_rect_pattern(
    dir1_count: int,
    dir1_spacing: float,
    dir2_count: int | None = 1,
    dir2_spacing: float | None = 0,
    feature_name: str | None = None,
) -> dict[str, Any]:
    """Create a Rectangular Pattern of the last feature. Duplicates a feature in a grid along two directions."""
    return dispatch_legacy(
        "catia_rect_pattern",
        {
            "dir1_count": dir1_count,
            "dir1_spacing": dir1_spacing,
            "dir2_count": dir2_count,
            "dir2_spacing": dir2_spacing,
            "feature_name": feature_name,
        },
    )


def catia_circ_pattern(
    count: int, angular_spacing: float | None = None, feature_name: str | None = None
) -> dict[str, Any]:
    """Create a Circular Pattern of the last feature. Duplicates a feature around a central axis."""
    return dispatch_legacy(
        "catia_circ_pattern",
        {"count": count, "angular_spacing": angular_spacing, "feature_name": feature_name},
    )


def catia_mirror(plane: str, feature_name: str | None = None) -> dict[str, Any]:
    """Mirror a feature or body about a plane. Creates a symmetric copy of the geometry."""
    return dispatch_legacy("catia_mirror", {"plane": plane, "feature_name": feature_name})


def catia_shell(thickness: float, faces_to_remove: list[Any] | None = None) -> dict[str, Any]:
    """Create a Shell feature: hollows out a solid leaving walls of specified thickness. Optionally remove faces to create openings."""
    return dispatch_legacy("catia_shell", {"thickness": thickness, "faces_to_remove": faces_to_remove})


def catia_draft(
    angle: float, face_name: str | None = None, pulling_direction: str | None = "xy"
) -> dict[str, Any]:
    """Add a Draft Angle to faces for mold-release purposes. Tapers faces by a given angle relative to a pulling direction."""
    return dispatch_legacy(
        "catia_draft", {"angle": angle, "face_name": face_name, "pulling_direction": pulling_direction}
    )


def catia_thickness(offset: float, face_name: str | None = None) -> dict[str, Any]:
    """Add or remove thickness from faces of a solid. Offsets faces inward or outward."""
    return dispatch_legacy("catia_thickness", {"offset": offset, "face_name": face_name})


def catia_list_features() -> dict[str, Any]:
    """List all features in the active Part Body with their names and types."""
    return dispatch_legacy("catia_list_features", {})


def catia_list_edges() -> dict[str, Any]:
    """List all edges of the active solid body with their names for use with fillet/chamfer."""
    return dispatch_legacy("catia_list_edges", {})


def catia_add_component(file_path: str) -> dict[str, Any]:
    """Add an existing CATPart or CATProduct file as a component in the active assembly. The component is inserted at the origin."""
    return dispatch_legacy("catia_add_component", {"file_path": file_path})


def catia_add_new_part(name: str | None = None) -> dict[str, Any]:
    """Create a new empty Part directly inside the active assembly. Returns the name of the created component."""
    return dispatch_legacy("catia_add_new_part", {"name": name})


def catia_fix_constraint(component_name: str) -> dict[str, Any]:
    """Fix a component in place (remove all degrees of freedom). Typically applied to the base/reference component."""
    return dispatch_legacy("catia_fix_constraint", {"component_name": component_name})


def catia_coincidence_constraint(
    component1: str, component2: str, element1: str | None = None, element2: str | None = None
) -> dict[str, Any]:
    """Create a Coincidence constraint between two components. Aligns axes, planes, or points of two components."""
    return dispatch_legacy(
        "catia_coincidence_constraint",
        {"component1": component1, "component2": component2, "element1": element1, "element2": element2},
    )


def catia_offset_constraint(component1: str, component2: str, offset: float) -> dict[str, Any]:
    """Create an Offset constraint between two faces/planes of two components. Maintains a constant distance between the reference elements."""
    return dispatch_legacy(
        "catia_offset_constraint", {"component1": component1, "component2": component2, "offset": offset}
    )


def catia_angle_constraint(component1: str, component2: str, angle: float) -> dict[str, Any]:
    """Create an Angle constraint between two components."""
    return dispatch_legacy(
        "catia_angle_constraint", {"component1": component1, "component2": component2, "angle": angle}
    )


def catia_move_component(
    component_name: str,
    tx: float | None = 0,
    ty: float | None = 0,
    tz: float | None = 0,
    rx: float | None = 0,
    ry: float | None = 0,
    rz: float | None = 0,
) -> dict[str, Any]:
    """Move a component by translation and/or rotation. Translation in mm, rotation in degrees."""
    return dispatch_legacy(
        "catia_move_component",
        {"component_name": component_name, "tx": tx, "ty": ty, "tz": tz, "rx": rx, "ry": ry, "rz": rz},
    )


def catia_list_components() -> dict[str, Any]:
    """List all components in the active assembly/product with their names and positions."""
    return dispatch_legacy("catia_list_components", {})


def catia_list_constraints() -> dict[str, Any]:
    """List all assembly constraints in the active product."""
    return dispatch_legacy("catia_list_constraints", {})


def catia_measure_distance(element1: str, element2: str) -> dict[str, Any]:
    """Measure the minimum distance between two geometry elements. Returns distance in mm."""
    return dispatch_legacy("catia_measure_distance", {"element1": element1, "element2": element2})


def catia_get_inertia(density: float | None = None) -> dict[str, Any]:
    """Get inertia properties of the active part: volume, surface area, center of gravity, mass (if density is defined), moments of inertia."""
    return dispatch_legacy("catia_get_inertia", {"density": density})


def catia_get_bounding_box() -> dict[str, Any]:
    """Get the bounding box of the active part. Returns min/max coordinates in mm."""
    return dispatch_legacy("catia_get_bounding_box", {})


def catia_get_parameters(filter: str | None = None) -> dict[str, Any]:
    """List all user-defined and computed parameters of the active part. Includes dimensions, formulas, and design tables."""
    return dispatch_legacy("catia_get_parameters", {"filter": filter})


def catia_set_parameter(name: str, value: float) -> dict[str, Any]:
    """Set the value of a named parameter in the active part. Useful for parametric design modifications."""
    return dispatch_legacy("catia_set_parameter", {"name": name, "value": value})


def catia_update_part() -> dict[str, Any]:
    """Force update/rebuild of the active part. Recalculates all features."""
    return dispatch_legacy("catia_update_part", {})


def catia_export(file_path: str, format: str | None = None) -> dict[str, Any]:
    """Export the active document to a file. Supported formats: STEP (.stp), IGES (.igs), STL (.stl), 3DXML (.3dxml), VRML (.wrl), PDF (2D drawings)."""
    return dispatch_legacy("catia_export", {"file_path": file_path, "format": format})


def catia_screenshot(file_path: str, width: int | None = 1920, height: int | None = 1080) -> dict[str, Any]:
    """Capture a screenshot of the current 3D view and save as image file. Supports PNG, JPG, BMP."""
    return dispatch_legacy("catia_screenshot", {"file_path": file_path, "width": width, "height": height})


def catia_set_view(view: str) -> dict[str, Any]:
    """Set the 3D view orientation. Standard views: front, back, top, bottom, left, right, isometric."""
    return dispatch_legacy("catia_set_view", {"view": view})


def catia_fit_all() -> dict[str, Any]:
    """Fit all geometry in the current 3D view (zoom to fit)."""
    return dispatch_legacy("catia_fit_all", {})


LEGACY_WRAPPERS = [
    catia_connect,
    catia_disconnect,
    catia_new_part,
    catia_new_product,
    catia_open_document,
    catia_save_document,
    catia_close_document,
    catia_list_documents,
    catia_get_active_document_info,
    catia_create_sketch,
    catia_close_sketch,
    catia_sketch_line,
    catia_sketch_rectangle,
    catia_sketch_centered_rectangle,
    catia_sketch_circle,
    catia_sketch_arc,
    catia_sketch_spline,
    catia_sketch_point,
    catia_sketch_constraint,
    catia_sketch_get_geometry,
    catia_pad,
    catia_pocket,
    catia_shaft,
    catia_groove,
    catia_fillet,
    catia_chamfer,
    catia_hole,
    catia_rect_pattern,
    catia_circ_pattern,
    catia_mirror,
    catia_shell,
    catia_draft,
    catia_thickness,
    catia_list_features,
    catia_list_edges,
    catia_add_component,
    catia_add_new_part,
    catia_fix_constraint,
    catia_coincidence_constraint,
    catia_offset_constraint,
    catia_angle_constraint,
    catia_move_component,
    catia_list_components,
    catia_list_constraints,
    catia_measure_distance,
    catia_get_inertia,
    catia_get_bounding_box,
    catia_get_parameters,
    catia_set_parameter,
    catia_update_part,
    catia_export,
    catia_screenshot,
    catia_set_view,
    catia_fit_all,
]
