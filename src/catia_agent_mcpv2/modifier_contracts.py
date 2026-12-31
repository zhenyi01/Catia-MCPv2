"""Explicit face-based R31 modifiers; legacy schemas are preserved separately."""
from __future__ import annotations

import math
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class FaceQuery(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    body_name: str = Field(min_length=1, max_length=120)


class ModifierArgs(FaceQuery):
    name: str = Field(min_length=1, max_length=120)


class ShellArgs(ModifierArgs):
    faces_to_remove: list[str] = Field(min_length=1, max_length=100)
    internal_thickness: float = Field(ge=0)
    external_thickness: float = Field(default=0, ge=0)

    @model_validator(mode="after")
    def thickness_nonzero(self) -> ShellArgs:
        if self.internal_thickness + self.external_thickness <= 0:
            raise ValueError("Shell needs positive total thickness")
        if len(set(self.faces_to_remove)) != len(self.faces_to_remove):
            raise ValueError("Face references must be distinct")
        return self


class ThicknessArgs(ModifierArgs):
    face_name: str = Field(min_length=1)
    offset: float

    @model_validator(mode="after")
    def nonzero(self) -> ThicknessArgs:
        if self.offset == 0:
            raise ValueError("Thickness offset must be nonzero")
        return self


class DraftArgs(ModifierArgs):
    face_name: str = Field(min_length=1)
    neutral_face: str = Field(min_length=1)
    pulling_vector: tuple[float, float, float]
    angle: float = Field(gt=-90, lt=90)
    # P0 certifies standard draft without a parting surface or automatic face propagation.
    mode: Literal["standard"] = "standard"

    @model_validator(mode="after")
    def direction_and_faces(self) -> DraftArgs:
        if self.face_name == self.neutral_face or self.angle == 0:
            raise ValueError("Distinct draft/neutral faces and a nonzero angle are required")
        if math.hypot(*self.pulling_vector) < 1e-12:
            raise ValueError("Pulling vector must be nonzero")
        return self


MODIFIER_MODELS: dict[str, type[BaseModel]] = {
    "catia_list_faces": FaceQuery, "catia_draft": DraftArgs,
    "catia_shell": ShellArgs, "catia_thickness": ThicknessArgs,
}
