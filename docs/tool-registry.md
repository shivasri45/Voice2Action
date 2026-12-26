# Voice2Action — Tool Registry Architecture (Phase 4)

## Single Source of Truth

`backend/app/tools/` is the authoritative source of truth for all tool definitions, schemas, permissions, and runtime handlers. `backend/app/compiler/catalog.py` derives compiler capabilities directly from `ToolRegistry` so the compiler and runtime can never drift.

## Execution Pipeline (`ToolRegistry.invoke`)

1. **Lookup**: Rejects unregistered tool IDs (`404 tool_not_found`).
2. **Input Validation**: Validates parameters against `ToolDefinition.input_model` (`422 tool_validation_error`).
3. **Permission Check**: Verifies all `required_permissions` exist in backend-constructed `ToolExecutionContext.authorized_capabilities` (`403 tool_permission_denied`).
4. **Configuration & Availability Check**: Verifies required env credentials exist (`503 tool_not_configured`).
5. **Confirmation Check**: Tools with `requires_confirmation=True` (such as `telegram.send_message`) require a single-use, payload-bound confirmation token from `ConfirmationManager`.
6. **Bounded Execution**: Runs the async handler under `asyncio.wait_for(..., timeout=default_timeout_seconds)`.
7. **Output Validation & Size Cap**: Validates handler output against `ToolDefinition.output_model` and `MAX_TOOL_OUTPUT_BYTES`, returning a normalized `ToolResult` (`succeeded`, `failed`, or `indeterminate`).
