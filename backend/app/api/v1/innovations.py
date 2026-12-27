"""Phase 7 API endpoints: patching, diff/restore, simulation, evidence, and explanations."""

import uuid

from fastapi import APIRouter, Depends, Query, Request, Response
from sqlalchemy.orm import Session

from app.compiler.patch_compiler import PatchProposalStore, WorkflowPatchCompiler
from app.compiler.patch_schema import (
    PatchCommitRequest,
    PatchPreviewRequest,
    PatchPreviewResponse,
    VersionCompareResponse,
)
from app.compiler.validator import validate_workflow_definition
from app.compiler.workflow_diff import compute_semantic_diff
from app.core.config import Settings, get_settings
from app.core.exceptions import ConflictError, DomainValidationError, NotFoundError
from app.db.session import get_db
from app.engine.simulator import (
    ScenarioCompareRequest,
    ScenarioCompareResponse,
    SimulationReport,
    SimulationRequest,
    simulate_workflow,
)
from app.integrations.sarvam.client import SarvamHttpClient
from app.integrations.sarvam.text_generation import SarvamLLMClient
from app.models.workflow import Workflow, WorkflowStatus, WorkflowVersion
from app.scheduler.manager import SchedulerManager
from app.schemas.workflow_api import WorkflowDetailResponse, WorkflowVersionResponse
from app.schemas.workflow_spec import WorkflowDefinition
from app.services.evidence_service import (
    EvidenceService,
    ExecutionEvidenceReport,
    ExecutionReceipt,
    render_receipt_markdown,
)
from app.services.explanation_service import (
    ExplainDiffRequest,
    ExplainRequest,
    ExplanationResponse,
    ExplanationService,
)
from app.services.workflow_service import WorkflowService
from app.tools.registry import ToolRegistry

router = APIRouter(tags=["phase7"])


def _load_wf_and_version(
    db: Session,
    workflow_id: uuid.UUID,
    version_id: uuid.UUID | None = None,
) -> tuple[Workflow, WorkflowVersion]:
    wf = db.get(Workflow, workflow_id)
    if wf is None:
        raise NotFoundError(f"Workflow '{workflow_id}' not found.")
    target_vid = version_id or wf.current_version_id
    if target_vid is None:
        raise DomainValidationError("Workflow has no current version.")
    ver = db.get(WorkflowVersion, target_vid)
    if ver is None or ver.workflow_id != wf.id:
        raise NotFoundError(
            f"Workflow version '{target_vid}' not found for workflow '{workflow_id}'."
        )
    return wf, ver


@router.post(
    "/workflows/{workflow_id}/patch/preview",
    response_model=PatchPreviewResponse,
)
async def preview_workflow_patch(
    workflow_id: uuid.UUID,
    payload: PatchPreviewRequest,
    request: Request,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> PatchPreviewResponse:
    """Propose and deterministically validate a natural-language workflow patch."""
    wf, ver = _load_wf_and_version(db, workflow_id, payload.base_version_id)
    if wf.status == WorkflowStatus.ARCHIVED.value:
        raise ConflictError("Archived workflows cannot be patched.")

    base_def = WorkflowDefinition.model_validate(ver.definition)
    sarvam_http: SarvamHttpClient = request.app.state.sarvam_http_client
    registry: ToolRegistry = request.app.state.tool_registry
    proposal_store: PatchProposalStore = request.app.state.patch_proposal_store

    compiler = WorkflowPatchCompiler(
        llm_client=SarvamLLMClient(sarvam_http, settings),
        registry=registry,
        settings=settings,
        proposal_store=proposal_store,
    )
    return await compiler.preview_patch(
        workflow_id=wf.id,
        base_version_id=ver.id,
        base_definition=base_def,
        request=payload,
    )


@router.post(
    "/workflows/{workflow_id}/patch/commit",
    response_model=WorkflowDetailResponse,
)
def commit_workflow_patch(
    workflow_id: uuid.UUID,
    payload: PatchCommitRequest,
    request: Request,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> WorkflowDetailResponse:
    """Commit a previously validated patch proposal as a new immutable version."""
    proposal_store: PatchProposalStore = request.app.state.patch_proposal_store
    scheduler_manager: SchedulerManager | None = getattr(
        request.app.state, "scheduler_manager", None
    )
    record = proposal_store.consume(
        proposal_id=payload.proposal_id,
        workflow_id=workflow_id,
    )
    validated, val_resp = validate_workflow_definition(
        record.proposed_definition.model_dump(mode="json"),
        settings=settings,
    )
    if not val_resp.valid or validated is None:
        raise DomainValidationError(
            "Proposed definition failed revalidation.",
            details={"errors": [e.model_dump() for e in val_resp.errors]},
        )

    service = WorkflowService(db, scheduler_manager=scheduler_manager)
    return service.apply_new_version_definition(
        workflow_id=workflow_id,
        expected_base_version_id=record.base_version_id,
        new_definition=validated,
        executable_changed=record.diff.requires_new_approval,
    )


@router.get(
    "/workflows/{workflow_id}/versions/{version_id}",
    response_model=WorkflowVersionResponse,
)
def get_workflow_version(
    workflow_id: uuid.UUID,
    version_id: uuid.UUID,
    db: Session = Depends(get_db),
) -> WorkflowVersionResponse:
    """Inspect a specific immutable historical workflow version."""
    return WorkflowService(db).get_workflow_version(
        workflow_id=workflow_id,
        version_id=version_id,
    )


@router.get(
    "/workflows/{workflow_id}/diff",
    response_model=VersionCompareResponse,
)
def compare_workflow_versions(
    workflow_id: uuid.UUID,
    request: Request,
    from_version_id: uuid.UUID = Query(...),
    to_version_id: uuid.UUID = Query(...),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> VersionCompareResponse:
    """Compute deterministic semantic diff between two immutable workflow versions."""
    _, from_ver = _load_wf_and_version(db, workflow_id, from_version_id)
    _, to_ver = _load_wf_and_version(db, workflow_id, to_version_id)
    registry: ToolRegistry = request.app.state.tool_registry

    diff = compute_semantic_diff(
        WorkflowDefinition.model_validate(from_ver.definition),
        WorkflowDefinition.model_validate(to_ver.definition),
        registry=registry,
        settings=settings,
    )
    return VersionCompareResponse(
        workflow_id=workflow_id,
        from_version_id=from_ver.id,
        from_version_number=from_ver.version_number,
        to_version_id=to_ver.id,
        to_version_number=to_ver.version_number,
        diff=diff,
    )


@router.post(
    "/workflows/{workflow_id}/versions/{version_id}/restore",
    response_model=WorkflowDetailResponse,
)
def restore_workflow_version(
    workflow_id: uuid.UUID,
    version_id: uuid.UUID,
    request: Request,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> WorkflowDetailResponse:
    """Safely restore a historical version by creating a new immutable version."""
    _, target_ver = _load_wf_and_version(db, workflow_id, version_id)
    validated, val_resp = validate_workflow_definition(
        target_ver.definition,
        settings=settings,
    )
    if not val_resp.valid or validated is None:
        raise DomainValidationError(
            "Historical version is incompatible with current workflow validation.",
            details={"errors": [e.model_dump() for e in val_resp.errors]},
        )

    scheduler_manager: SchedulerManager | None = getattr(
        request.app.state, "scheduler_manager", None
    )
    service = WorkflowService(db, scheduler_manager=scheduler_manager)
    return service.apply_new_version_definition(
        workflow_id=workflow_id,
        expected_base_version_id=None,
        new_definition=validated,
        executable_changed=True,
    )


@router.post(
    "/workflows/{workflow_id}/simulate",
    response_model=SimulationReport,
)
def simulate_workflow_endpoint(
    workflow_id: uuid.UUID,
    payload: SimulationRequest,
    request: Request,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> SimulationReport:
    """Run deterministic offline simulation without invoking external side effects."""
    wf, ver = _load_wf_and_version(db, workflow_id, payload.workflow_version_id)
    registry: ToolRegistry = request.app.state.tool_registry
    definition = WorkflowDefinition.model_validate(ver.definition)
    return simulate_workflow(
        workflow_id=wf.id,
        workflow_version_id=ver.id,
        definition=definition,
        registry=registry,
        settings=settings,
        request=payload,
    )


@router.post(
    "/workflows/{workflow_id}/scenarios/compare",
    response_model=ScenarioCompareResponse,
)
def compare_workflow_scenarios(
    workflow_id: uuid.UUID,
    payload: ScenarioCompareRequest,
    request: Request,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> ScenarioCompareResponse:
    """Compare multiple what-if simulation scenarios without external side effects."""
    wf, ver = _load_wf_and_version(db, workflow_id, payload.workflow_version_id)
    registry: ToolRegistry = request.app.state.tool_registry
    definition = WorkflowDefinition.model_validate(ver.definition)
    results = [
        simulate_workflow(
            workflow_id=wf.id,
            workflow_version_id=ver.id,
            definition=definition,
            registry=registry,
            settings=settings,
            request=SimulationRequest(
                workflow_version_id=ver.id,
                scenario_name=sc.name,
                node_outputs=sc.node_outputs,
                simulated_now=sc.simulated_now,
            ),
        )
        for sc in payload.scenarios
    ]
    return ScenarioCompareResponse(
        workflow_id=wf.id,
        workflow_version_id=ver.id,
        results=results,
    )


@router.get("/runs/{run_id}/evidence", response_model=ExecutionEvidenceReport)
def get_run_evidence(
    run_id: uuid.UUID,
    request: Request,
    db: Session = Depends(get_db),
) -> ExecutionEvidenceReport:
    """Return structured, sanitized execution evidence from persisted run records."""
    registry: ToolRegistry = request.app.state.tool_registry
    return EvidenceService(db, registry=registry).build_evidence_report(run_id)


@router.get("/runs/{run_id}/receipt")
def download_run_receipt(
    run_id: uuid.UUID,
    request: Request,
    format: str = Query(default="json", pattern="^(json|markdown)$"),
    db: Session = Depends(get_db),
) -> Response:
    """Download sanitized execution receipt as JSON (with SHA-256 checksum) or Markdown."""
    registry: ToolRegistry = request.app.state.tool_registry
    receipt: ExecutionReceipt = EvidenceService(db, registry=registry).build_receipt(run_id)
    if format == "markdown":
        md = render_receipt_markdown(receipt)
        return Response(
            content=md,
            media_type="text/markdown; charset=utf-8",
            headers={
                "Content-Disposition": f'attachment; filename="receipt-{run_id}.md"',
                "Cache-Control": "no-store",
            },
        )
    return Response(
        content=receipt.model_dump_json(indent=2),
        media_type="application/json",
        headers={
            "Content-Disposition": f'attachment; filename="receipt-{run_id}.json"',
            "Cache-Control": "no-store",
        },
    )


@router.post("/runs/{run_id}/explain", response_model=ExplanationResponse)
async def explain_run_execution(
    run_id: uuid.UUID,
    payload: ExplainRequest,
    request: Request,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> ExplanationResponse:
    """Generate a multilingual explanation of actual run evidence via Sarvam LLM."""
    registry: ToolRegistry = request.app.state.tool_registry
    sarvam_http: SarvamHttpClient = request.app.state.sarvam_http_client
    report = EvidenceService(db, registry=registry).build_evidence_report(run_id)
    return await ExplanationService(sarvam_http, settings).explain_run(report, payload.language)


@router.post("/workflows/{workflow_id}/explain-diff", response_model=ExplanationResponse)
async def explain_workflow_diff(
    workflow_id: uuid.UUID,
    payload: ExplainDiffRequest,
    request: Request,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> ExplanationResponse:
    """Generate a multilingual explanation of a semantic workflow diff."""
    _load_wf_and_version(db, workflow_id)
    sarvam_http: SarvamHttpClient = request.app.state.sarvam_http_client
    return await ExplanationService(sarvam_http, settings).explain_diff(
        payload.diff, payload.language
    )
