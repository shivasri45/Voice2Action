# Voice2Action — Judge Q&A

1. **How is Voice2Action different from ChatGPT?**
   ChatGPT gives a one-time conversational answer. Voice2Action compiles intent into a persistent, versioned, schedulable DAG workflow with preflight checks, approvals, and auditable execution receipts.
2. **How is it different from n8n or Zapier?**
   n8n/Zapier require manual UI wiring and technical configuration. Voice2Action lets users create and *patch* workflows in Hindi, English, or Hinglish, and provides built-in offline what-if simulation before touching external APIs.
3. **Why use Sarvam AI?**
   Sarvam Saaras (`saaras:v4`), `sarvam-105b`, and Bulbul (`bulbul:v3`) natively support Hindi, English, and codemix Hinglish speech, structured JSON generation, and natural-sounding voice feedback.
4. **Why not let the LLM execute everything?**
   LLMs are non-deterministic. In Voice2Action, the LLM compiles and patches declarative schemas; a deterministic Python/NetworkX engine handles execution order, conditions, retries, and permissions.
5. **How do you prevent hallucinated tool calls?**
   Every tool is registered in a single authoritative `ToolRegistry` (`app/tools/`). Unknown tools, invalid parameters, and forbidden credential keys are rejected deterministically before persistence or execution.
6. **How do you handle ambiguous commands?**
   The compiler returns `status="needs_clarification"` with structured questions, and preserves user answers across rounds until all required parameters are valid.
7. **How does conditional execution work?**
   `ConditionNode`s evaluate declarative `ConditionExpression`s (`gt`, `eq`, `contains`, etc.) without `eval()`/`exec()`, marking inactive branches as `skipped` and respecting `truncated=true` partial-data safety.
8. **How do you schedule workflows?**
   Approved scheduled workflows are stored in PostgreSQL/SQLite (`WorkflowSchedule`) and triggered by single-process `APScheduler 3.x` (`CronTrigger` + `ZoneInfo`) with atomic `ScheduleOccurrence` deduplication.
9. **What happens when the server restarts?**
   Startup reconciliation marks unfinished runs `interrupted` (or `indeterminate` for in-flight external writes), records missed occurrences as `missed` without replaying them, and restores active schedules.
10. **What happens if Telegram times out?**
    `telegram.send_message` never auto-retries on ambiguous timeouts; it transitions to `indeterminate` so duplicate messages are not sent blindly.
11. **How does workflow patching work?**
    Sarvam LLM proposes minimal typed operations (`WorkflowPatch`), which are applied to a copy, fully revalidated, diffed deterministically (`compute_semantic_diff`), and committed via a single-use `proposal_id` bound to the base version.
12. **Why is simulation safe?**
    Offline simulation (`app/engine/simulator.py`) uses a separate execution path that never calls `external_write` handlers, requires no credentials, and creates no `WorkflowRun` or schedule records.
13. **How do you prove execution occurred?**
    `EvidenceService` builds receipts from persisted `WorkflowRun`/`StepRun` rows, distinguishing `provider_confirmed` (e.g., Telegram `message_id`) from `application_observed` and `derived_condition_result`, with a canonical SHA-256 checksum.
14. **What are the current limitations?**
    Single-user prototype (optional `DEMO_ACCESS_TOKEN` for public demo protection, no multi-user RBAC), single-process scheduler (`--workers 1`), and sequential DAG execution (no multi-parent joins).
15. **How would the system scale in the future?**
    Replace `LocalExecutionManager` with a durable queue/worker pool, add distributed scheduler leader election, and introduce OAuth/per-user encrypted credential vaults.
