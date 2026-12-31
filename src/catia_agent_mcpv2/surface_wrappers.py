"""Generated surface-profile wrappers. Regenerate from contracts/upstream78.json."""

from __future__ import annotations

from typing import Any

from catia_agent_mcpv2.service import dispatch_legacy


def catia_gsd_create_geoset(name: str | None = "GSD_Set") -> dict[str, Any]:
    """Create a new Geometrical Set (HybridBody) in the active Part and make it the active target for subsequent GSD elements."""
    return dispatch_legacy("catia_gsd_create_geoset", {"name": name})


def catia_gsd_set_active_geoset(name: str) -> dict[str, Any]:
    """Select which Geometrical Set receives subsequently created GSD elements."""
    return dispatch_legacy("catia_gsd_set_active_geoset", {"name": name})


def catia_gsd_list_elements() -> dict[str, Any]:
    """List all geometrical sets with their wireframe/surface elements and sketches, plus sketches in solid bodies. Use this to find element names for other GSD tools."""
    return dispatch_legacy("catia_gsd_list_elements", {})


def catia_gsd_point(x: float, y: float, z: float, name: str | None = None) -> dict[str, Any]:
    """Create a 3D point at (x, y, z). Coordinates in mm."""
    return dispatch_legacy("catia_gsd_point", {"x": x, "y": y, "z": z, "name": name})


def catia_gsd_line(point1: Any, point2: Any, name: str | None = None) -> dict[str, Any]:
    """Create a 3D line between two points. Each point is an existing element name or [x, y, z] coordinates."""
    return dispatch_legacy("catia_gsd_line", {"point1": point1, "point2": point2, "name": name})


def catia_gsd_plane_offset(
    base_plane: str, offset: float, reverse: bool | None = False, name: str | None = None
) -> dict[str, Any]:
    """Create a plane offset from a reference plane. Reference is 'xy', 'yz', 'zx', or the name of an existing plane element."""
    return dispatch_legacy(
        "catia_gsd_plane_offset",
        {"base_plane": base_plane, "offset": offset, "reverse": reverse, "name": name},
    )


def catia_gsd_plane_3points(point1: Any, point2: Any, point3: Any, name: str | None = None) -> dict[str, Any]:
    """Create a plane through three points (element names or [x,y,z])."""
    return dispatch_legacy(
        "catia_gsd_plane_3points", {"point1": point1, "point2": point2, "point3": point3, "name": name}
    )


def catia_gsd_spline(
    points: list[Any], closed: bool | None = False, name: str | None = None
) -> dict[str, Any]:
    """Create a 3D spline through a list of points. Each point is an existing element name or [x, y, z] coordinates in mm."""
    return dispatch_legacy("catia_gsd_spline", {"points": points, "closed": closed, "name": name})


def catia_gsd_circle(
    center: Any, support_plane: str, radius: float, name: str | None = None
) -> dict[str, Any]:
    """Create a full 3D circle from a center point, a support plane, and a radius. Useful as a section for multi-sections surfaces."""
    return dispatch_legacy(
        "catia_gsd_circle", {"center": center, "support_plane": support_plane, "radius": radius, "name": name}
    )


def catia_gsd_project(element: str, support: str, name: str | None = None) -> dict[str, Any]:
    """Project a curve/point onto a support surface or plane."""
    return dispatch_legacy("catia_gsd_project", {"element": element, "support": support, "name": name})


def catia_gsd_intersection(element1: str, element2: str, name: str | None = None) -> dict[str, Any]:
    """Create the intersection of two elements (e.g. surface ∩ plane)."""
    return dispatch_legacy(
        "catia_gsd_intersection", {"element1": element1, "element2": element2, "name": name}
    )


def catia_gsd_multi_section_surface(
    sections: list[Any],
    guides: list[Any] | None = None,
    orientations: list[Any] | None = None,
    name: str | None = None,
) -> dict[str, Any]:
    """Create a Multi-sections Surface (loft) through 2+ section curves (sketches, circles, splines...), optionally following guide curves. Sections should be listed in order along the lofting direction."""
    return dispatch_legacy(
        "catia_gsd_multi_section_surface",
        {"sections": sections, "guides": guides, "orientations": orientations, "name": name},
    )


def catia_gsd_sweep(profile: str, guide: str, name: str | None = None) -> dict[str, Any]:
    """Create a swept surface by sweeping a profile curve along a guide curve (explicit sweep)."""
    return dispatch_legacy("catia_gsd_sweep", {"profile": profile, "guide": guide, "name": name})


def catia_gsd_extrude(
    profile: str, direction: list[Any], limit1: float, limit2: float | None = 0, name: str | None = None
) -> dict[str, Any]:
    """Extrude a profile (curve/sketch) into a surface along a direction vector. limit1/limit2 are the extents on each side (mm)."""
    return dispatch_legacy(
        "catia_gsd_extrude",
        {"profile": profile, "direction": direction, "limit1": limit1, "limit2": limit2, "name": name},
    )


def catia_gsd_revolve(
    profile: str, axis: str, angle1: float | None = 360, angle2: float | None = 0, name: str | None = None
) -> dict[str, Any]:
    """Revolve a profile curve around an axis line to create a surface of revolution. Angles in degrees."""
    return dispatch_legacy(
        "catia_gsd_revolve",
        {"profile": profile, "axis": axis, "angle1": angle1, "angle2": angle2, "name": name},
    )


def catia_gsd_fill(boundaries: list[Any], name: str | None = None) -> dict[str, Any]:
    """Create a Fill surface bounded by a closed contour of curves (one closed curve or several connected curves)."""
    return dispatch_legacy("catia_gsd_fill", {"boundaries": boundaries, "name": name})


def catia_gsd_blend(curve1: str, curve2: str, name: str | None = None) -> dict[str, Any]:
    """Create a Blend surface connecting two curves."""
    return dispatch_legacy("catia_gsd_blend", {"curve1": curve1, "curve2": curve2, "name": name})


def catia_gsd_offset_surface(
    surface: str, offset: float, reverse: bool | None = False, name: str | None = None
) -> dict[str, Any]:
    """Create a surface offset from an existing surface."""
    return dispatch_legacy(
        "catia_gsd_offset_surface", {"surface": surface, "offset": offset, "reverse": reverse, "name": name}
    )


def catia_gsd_join(elements: list[Any], name: str | None = None) -> dict[str, Any]:
    """Join (assemble) two or more curves or surfaces into one element."""
    return dispatch_legacy("catia_gsd_join", {"elements": elements, "name": name})


def catia_gsd_split(
    element: str, cutter: str, reverse: bool | None = False, name: str | None = None
) -> dict[str, Any]:
    """Split an element by a cutting element, keeping one side. Use orientation to flip which side is kept."""
    return dispatch_legacy(
        "catia_gsd_split", {"element": element, "cutter": cutter, "reverse": reverse, "name": name}
    )


def catia_gsd_trim(
    element1: str,
    element2: str,
    reverse1: bool | None = False,
    reverse2: bool | None = False,
    name: str | None = None,
) -> dict[str, Any]:
    """Mutually trim two elements, keeping one side of each. Use reverse flags to flip which sides are kept."""
    return dispatch_legacy(
        "catia_gsd_trim",
        {
            "element1": element1,
            "element2": element2,
            "reverse1": reverse1,
            "reverse2": reverse2,
            "name": name,
        },
    )


def catia_gsd_symmetry(element: str, plane: str, name: str | None = None) -> dict[str, Any]:
    """Mirror an element about a plane ('xy', 'yz', 'zx', or plane name)."""
    return dispatch_legacy("catia_gsd_symmetry", {"element": element, "plane": plane, "name": name})


def catia_gsd_thick_surface(surface: str, thickness1: float, thickness2: float | None = 0) -> dict[str, Any]:
    """Turn a surface into a SOLID by adding thickness (Part Design ThickSurface). The solid is created in the active body."""
    return dispatch_legacy(
        "catia_gsd_thick_surface", {"surface": surface, "thickness1": thickness1, "thickness2": thickness2}
    )


def catia_gsd_close_surface(surface: str) -> dict[str, Any]:
    """Turn a closed (watertight) surface into a SOLID (Part Design CloseSurface). The solid is created in the active body."""
    return dispatch_legacy("catia_gsd_close_surface", {"surface": surface})


SURFACE_WRAPPERS = [
    catia_gsd_create_geoset,
    catia_gsd_set_active_geoset,
    catia_gsd_list_elements,
    catia_gsd_point,
    catia_gsd_line,
    catia_gsd_plane_offset,
    catia_gsd_plane_3points,
    catia_gsd_spline,
    catia_gsd_circle,
    catia_gsd_project,
    catia_gsd_intersection,
    catia_gsd_multi_section_surface,
    catia_gsd_sweep,
    catia_gsd_extrude,
    catia_gsd_revolve,
    catia_gsd_fill,
    catia_gsd_blend,
    catia_gsd_offset_surface,
    catia_gsd_join,
    catia_gsd_split,
    catia_gsd_trim,
    catia_gsd_symmetry,
    catia_gsd_thick_surface,
    catia_gsd_close_surface,
]
