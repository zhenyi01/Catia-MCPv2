"""Explicit STEP-derived mesh publication; no implicit native STL replacement."""
from pydantic import BaseModel, ConfigDict, Field

MESH_TOOL = "catia_publish_step_mesh"


class PublishStepMesh(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, strict=True)
    source_step_file: str = Field(min_length=1)
    source_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    package_path: str = Field(min_length=1)
    linear_deflection_mm: float = Field(default=0.002, ge=0.001, le=0.05)
    angular_deflection_rad: float = Field(default=0.08, ge=0.02, le=0.3)
    max_volume_relative_error: float = Field(default=0.005, ge=1e-8, le=0.01)
    max_bounds_error_mm: float = Field(default=0.05, ge=0.001, le=0.1)
    max_triangles: int = Field(default=250000, ge=100, le=250000)
    overwrite: bool = False
