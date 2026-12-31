"""Narrow, typed ShapeFactory extensions; never dispatch a caller-supplied COM method."""
from __future__ import annotations

from typing import TYPE_CHECKING, Any

from mcp.server import MCPServer
from mcp.types import ToolAnnotations
from pydantic import BaseModel, ConfigDict, Field, model_validator

from catia_agent_mcpv2.contracts import CommandMeta

if TYPE_CHECKING:
    from catia_agent_mcpv2.service import CatiaService

PROFILE = "shape_factory_experimental"
MUTATIONS = frozenset({"catia_rib", "catia_slot", "catia_stiffener"})
STATUS_TOOL = "catia_get_feature_status"


class ShapeMutationMeta(CommandMeta):
    request_id: str = Field(min_length=8, max_length=128)
    document_id: str = Field(min_length=1)
    expected_state_version: int = Field(ge=0)

    @model_validator(mode="after")
    def explicit_document(self) -> ShapeMutationMeta:
        if self.document_id.strip() == "active" or not self.document_id.strip():
            raise ValueError("document_id must identify a specific document, not active")
        return self


class FeatureStatusArgs(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    body_name: str = Field(min_length=1, max_length=256)
    feature_name: str = Field(min_length=1, max_length=256)


class SweepArgs(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    body_name: str = Field(min_length=1, max_length=256)
    profile_sketch: str = Field(min_length=1, max_length=256)
    center_sketch: str = Field(min_length=1, max_length=256)
    name: str = Field(min_length=1, max_length=256)

    @model_validator(mode="after")
    def different_sketches(self) -> SweepArgs:
        if self.profile_sketch == self.center_sketch:
            raise ValueError("profile_sketch and center_sketch must differ")
        return self


class StiffenerArgs(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    body_name: str = Field(min_length=1, max_length=256)
    profile_sketch: str = Field(min_length=1, max_length=256)
    name: str = Field(min_length=1, max_length=256)
    thickness_mm: float = Field(gt=0, le=10000, allow_inf_nan=False)
    symmetric: bool = False


ARGUMENT_MODELS: dict[str, type[BaseModel]] = {
    "catia_rib": SweepArgs, "catia_slot": SweepArgs, "catia_stiffener": StiffenerArgs,
    STATUS_TOOL: FeatureStatusArgs,
}


def require_context(meta: CommandMeta) -> None:
    if ({"request_id", "document_id", "expected_state_version"} - meta.model_fields_set
            or not meta.document_id or meta.document_id == "active" or meta.expected_state_version is None):
        raise ValueError("Explicit request_id, document_id (not active), expected_state_version are required")


def register(server: MCPServer[Any], service: CatiaService, profiles: set[str]) -> None:
    def catia_get_feature_status(body_name: str, feature_name: str, meta: CommandMeta | None = None) -> dict[str, Any]:
        """Read Part.IsUpToDate and IsInactive for one uniquely named direct Body shape. Never Update.

        A current feature is not proof of correct dimensions, material removal or drawing compliance.
        """
        return service.call(STATUS_TOOL, {"body_name": body_name, "feature_name": feature_name}, meta).as_dict()

    def catia_rib(arguments: SweepArgs, meta: ShapeMutationMeta) -> dict[str, Any]:
        """EXPERIMENTAL: AddNewRib(profile Sketch, center Sketch). Path must intersect the profile interior.

        MainBody only. Requires explicit state context; no automatic geometric approximation or rollback.
        """
        return service.call("catia_rib", arguments.model_dump(), meta).as_dict()

    def catia_slot(arguments: SweepArgs, meta: ShapeMutationMeta) -> dict[str, Any]:
        """EXPERIMENTAL: AddNewSlot(profile Sketch, center Sketch); verifies material removal.

        MainBody only. Path must cross the profile interior. Never retry a partially failed mutation blindly.
        """
        return service.call("catia_slot", arguments.model_dump(), meta).as_dict()

    def catia_stiffener(arguments: StiffenerArgs, meta: ShapeMutationMeta) -> dict[str, Any]:
        """EXPERIMENTAL: AddNewStiffener(profile Sketch), From Side mode; thickness_mm is total thickness.

        R31 From Side native Thickness is assigned the total requested width, including symmetric mode. MainBody only.
        """
        return service.call("catia_stiffener", arguments.model_dump(), meta).as_dict()

    server.add_tool(catia_get_feature_status, structured_output=True, annotations=ToolAnnotations(
        read_only_hint=True, destructive_hint=False, idempotent_hint=True, open_world_hint=False))
    if PROFILE in profiles:
        for function in (catia_rib, catia_slot, catia_stiffener):
            server.add_tool(function, structured_output=True, annotations=ToolAnnotations(
                read_only_hint=False, destructive_hint=True, idempotent_hint=False, open_world_hint=False))
