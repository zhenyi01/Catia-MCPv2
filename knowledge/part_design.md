# Part Design stable-feature rules

Use origin planes or explicit published datums. Close and update every sketch before consuming it. Prefer a simple positive root Pad, or one 360-degree Shaft when an axial section governs a predominantly revolved part; use an independent Groove for a revolved cavity. Then add secondary masses, final subtractive features, and edge finishing.

Create native Holes from constrained positioning sketches. `UpdateObject` and a tree entry do not prove a cut: for a critical Hole use `direction=auto_into_material` or explicit direction verification, require a positive before/after volume delta, and confirm opening, signed span, and analytic cylinders in the fresh STEP.

CATIA V5 R31 `ShapeFactory.AddNewCircPattern` has 12 arguments on this machine: shape, radial count, angular count, radial step, angular step, radial position, angular position, rotation-center reference, rotation-axis reference, reversed-axis flag, rotation angle, and radius-aligned flag. Canonical calls must name stable datum elements through `rotation_center_name` and `axis_name`; never pattern about a transient feature edge or inferred localized axis.
