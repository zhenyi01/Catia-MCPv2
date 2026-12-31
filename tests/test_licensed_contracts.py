from uuid import uuid4

import pytest
from pydantic import ValidationError

from catia_agent_mcpv2.contracts import CommandMeta, CoreCommandName, ErrorCode
from catia_agent_mcpv2.licensed_contracts import LICENSE_MODELS, LICENSE_MUTATIONS
from catia_agent_mcpv2.service import MUTATING_TOOLS


@pytest.mark.parametrize("tool", sorted(LICENSE_MODELS))
def test_unlicensed_commands_are_registered_with_closed_contracts(tool):
    assert tool in {item.value for item in CoreCommandName}
    LICENSE_MODELS[tool].model_validate({})
    with pytest.raises(ValidationError):
        LICENSE_MODELS[tool].model_validate({"raw_com": "Application.Quit"})


@pytest.mark.parametrize("tool", sorted(LICENSE_MUTATIONS))
def test_unlicensed_mutations_require_context(tool, mock_service):
    assert tool in MUTATING_TOOLS
    result = mock_service.call(tool, {}, CommandMeta(request_id="license-context-missing"))
    assert result.error_code == ErrorCode.INVALID_ARGUMENT


@pytest.mark.parametrize("tool", sorted(LICENSE_MODELS))
def test_unlicensed_commands_never_mock_success(tool, mock_service):
    meta = CommandMeta(
        request_id="license-" + uuid4().hex,
        document_id="license-probe",
        expected_state_version=0,
    )
    result = mock_service.call(tool, {}, meta)
    assert result.error_code == ErrorCode.UNSUPPORTED_CAPABILITY
