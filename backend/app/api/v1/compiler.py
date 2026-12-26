"""Compiler and tool catalog API endpoints."""

from fastapi import APIRouter, Depends, Request

from app.compiler.catalog import list_tool_capabilities
from app.compiler.compiler import WorkflowCompiler
from app.compiler.schemas import (
    CompileRequest,
    CompileResult,
    ToolCatalogResponse,
    ValidateWorkflowRequest,
    ValidateWorkflowResponse,
)
from app.compiler.validator import validate_workflow_definition
from app.core.config import Settings, get_settings
from app.integrations.sarvam.client import SarvamHttpClient
from app.integrations.sarvam.text_generation import SarvamLLMClient

router = APIRouter(tags=["compiler"])


def get_workflow_compiler(
    request: Request,
    settings: Settings = Depends(get_settings),
) -> WorkflowCompiler:
    """Dependency providing a WorkflowCompiler backed by shared SarvamHttpClient."""
    http_client: SarvamHttpClient = request.app.state.sarvam_http_client
    llm_client = SarvamLLMClient(http_client=http_client, settings=settings)
    return WorkflowCompiler(llm_client=llm_client, settings=settings)


@router.get("/tools/catalog", response_model=ToolCatalogResponse)
def get_tool_catalog(
    request: Request,
    settings: Settings = Depends(get_settings),
) -> ToolCatalogResponse:
    """Return sanitized declarative tool capability metadata and availability."""
    registry = getattr(request.app.state, "tool_registry", None)
    integration_service = getattr(request.app.state, "integration_service", None)
    verified_map = (
        integration_service.verified_map() if integration_service is not None else None
    )
    return ToolCatalogResponse(
        tools=list_tool_capabilities(
            registry=registry,
            settings=settings,
            verified_integrations=verified_map,
        )
    )


@router.post("/compiler/compile", response_model=CompileResult)
async def compile_workflow_endpoint(
    payload: CompileRequest,
    compiler: WorkflowCompiler = Depends(get_workflow_compiler),
) -> CompileResult:
    """Compile natural-language instructions into a validated draft workflow."""
    return await compiler.compile_workflow(payload)


@router.post("/compiler/validate", response_model=ValidateWorkflowResponse)
def validate_workflow_endpoint(
    payload: ValidateWorkflowRequest,
    settings: Settings = Depends(get_settings),
) -> ValidateWorkflowResponse:
    """Deterministically validate a workflow definition without invoking an LLM."""
    _workflow, result = validate_workflow_definition(
        payload.definition,
        settings=settings,
    )
    return result
