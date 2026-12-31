"""Component-instance administration and BOM export contracts."""
from pydantic import BaseModel, Field

from catia_agent_mcpv2.datum_contracts import Name, Strict


class ComponentName(Strict):
    name: Name


class DuplicateComponent(ComponentName):
    new_name: Name | None = None


class ExportBomCsv(Strict):
    file_path: str = Field(min_length=1, max_length=4096)
    overwrite: bool = False


ASSEMBLY_ADMIN_MODELS: dict[str, type[BaseModel]] = {
    "catia_activate_component_shape": ComponentName,
    "catia_duplicate_component": DuplicateComponent,
    "catia_export_bom_csv": ExportBomCsv,
}
ASSEMBLY_ADMIN_MUTATIONS = frozenset(ASSEMBLY_ADMIN_MODELS)
