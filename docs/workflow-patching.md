# Voice2Action — Natural-Language Workflow Patching & Rollback (Phase 7)

## Patch Operations (`app/compiler/patch_schema.py`)

Supported discriminated-union operations:
- `update_trigger`
- `update_node_parameters`
- `update_condition`
- `add_node`
- `remove_node`
- `add_edge`
- `remove_edge`
- `rename_workflow`

## Validation, Proposal Integrity & Version Safety

1. **Preview (`POST /api/v1/workflows/{id}/patch/preview`)**: `WorkflowPatchCompiler` uses Sarvam LLM (`LLMPatchEnvelope`) with bounded single-retry correction, applies operations to a deep copy (`apply_workflow_patch`), runs `validate_workflow_definition`, computes an authoritative backend `WorkflowSemanticDiff` (`compute_semantic_diff`), and issues a short-lived single-use `proposal_id`.
2. **Commit (`POST /api/v1/workflows/{id}/patch/commit`)**: Consumes `proposal_id`, verifies `current_version_id == base_version_id` (stale-update protection), revalidates the definition, creates a new immutable `WorkflowVersion`, and pauses any active schedule until the new version is explicitly approved.
3. **Version Inspection & Safe Rollback**:
   - `GET /api/v1/workflows/{id}/versions/{version_id}`
   - `GET /api/v1/workflows/{id}/diff?from_version_id=...&to_version_id=...`
   - `POST /api/v1/workflows/{id}/versions/{version_id}/restore` (creates a new immutable version from historical state; never mutates or deletes prior versions and does not undo past external actions).
