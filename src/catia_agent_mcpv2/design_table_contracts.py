"""Bounded Knowledgeware DesignTable contracts."""
from pydantic import BaseModel, Field

from catia_agent_mcpv2.datum_contracts import Name, Strict


class DesignTableLocation(Strict):
    name: Name


class CreateDesignTable(DesignTableLocation):
    file_path: str = Field(min_length=1, max_length=4096)
    associations: dict[Name, Name] = Field(min_length=1, max_length=100)
    comment: str = Field(default="Created by CATIA MCPv2", max_length=1024)
    copy_mode: bool = True
    horizontal: bool = False


class SetDesignTableConfiguration(DesignTableLocation):
    configuration: int = Field(ge=1, le=32767)


DESIGN_TABLE_MODELS: dict[str, type[BaseModel]] = {
    "catia_create_design_table": CreateDesignTable,
    "catia_get_design_table": DesignTableLocation,
    "catia_set_design_table_configuration": SetDesignTableConfiguration,
}
DESIGN_TABLE_MUTATIONS = {
    "catia_create_design_table",
    "catia_set_design_table_configuration",
}
