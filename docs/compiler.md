# Voice2Action — Voice-to-Workflow Compiler (Phase 3)

## Compilation Pipeline

1. **Input Normalization**: Validates instruction length (`<= compiler_max_instruction_length`), IANA timezone, and clarification count; strips control characters.
2. **Tool Capability Catalog**: Injects sanitized tool metadata (IDs, descriptions, input/output schemas) into the versioned compiler prompt (`COMPILER_PROMPT_VERSION = "1.0"`).
3. **Sarvam LLM Structured Generation**: Calls `SarvamLLMClient.generate_structured(..., LLMCompilerEnvelope, temperature=0.1)` with untrusted user input isolated in the `user` JSON payload.
4. **Deterministic Validation**:
   - Pydantic `WorkflowDefinition` schema check (`extra="forbid"`, credential-key rejection).
   - Tool catalog & parameter schema validation (`validator.py`).
   - NetworkX DAG validation (`graph_validator.py`): acyclicity, depth limit, connectivity, branch uniqueness, and Phase 3 join rejection (`in_degree > 1`).
   - Schedule validation (`schedule_validator.py`): 5-field cron via `croniter`, IANA timezone, impossible-date rejection, next-run preview.
   - Output reference & type validation (`reference_validator.py`): strict ancestor check, output field existence, and type compatibility for `NodeOutputRef` and condition operators.
5. **Bounded Correction**: At most 1 semantic correction call is allowed if the generated workflow fails deterministic validation.
6. **Result States**: `compiled` (`execution_ready=false` for planned tools), `needs_clarification`, `unsupported`, or `invalid`.

## Graph & Branch Semantics

- **Linear & Branching DAGs**: Supported (`action` and `condition` nodes).
- **Condition Branches**: Edges leaving a `condition` node must specify `branch: "true"` or `branch: "false"`.
- **Joins**: Multi-parent joins (`in_degree > 1`) are explicitly rejected in Phase 3 to keep branch reachability and output-reference availability unambiguous.
- **No Loops / No Eval**: Cyclic graphs and arbitrary code execution are deterministically rejected.

## Security Boundaries

- System prompts are never treated as the sole security boundary; all tool IDs, parameters, references, cron schedules, and graph structures are enforced deterministically in Python.
- Compiled workflows are never automatically persisted or activated.
- Provider failures raise HTTP 429/502/503/504 errors rather than being misclassified as `unsupported`.

## API Endpoints

- `GET /api/v1/tools/catalog`
- `POST /api/v1/compiler/compile`
- `POST /api/v1/compiler/validate` (deterministic only; never invokes LLM)
