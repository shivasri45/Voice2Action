"""Evaluation runner for the Voice2Action Phase 3 compiler.

Usage:
  Offline deterministic validation check (0 API calls):
    .\.venv\Scripts\python.exe evals/run_eval.py --mode offline

  Opt-in live Sarvam LLM evaluation (consumes API credits):
    $env:SARVAM_API_KEY="your-key"
    .\.venv\Scripts\python.exe evals/run_eval.py --mode live
"""

import argparse
import asyncio
import json
import time
from pathlib import Path
from typing import Any

from app.compiler.compiler import WorkflowCompiler
from app.compiler.schemas import CompileRequest
from app.compiler.validator import validate_workflow_definition
from app.core.config import Settings
from app.integrations.sarvam.client import SarvamHttpClient
from app.integrations.sarvam.text_generation import SarvamLLMClient

DATASET_PATH = Path(__file__).parent / "dataset.json"


def run_offline_check() -> int:
    """Verify dataset integrity and deterministic validator baseline."""
    cases: list[dict[str, Any]] = json.loads(DATASET_PATH.read_text(encoding="utf-8"))
    settings = Settings(app_env="test")

    # Verify sample golden workflow passes deterministic validator
    golden_workflow = {
        "schema_version": "1.0",
        "name": "Eval Golden Check",
        "trigger": {"type": "schedule", "cron": "0 10 * * 1", "timezone": "Asia/Kolkata"},
        "nodes": [
            {
                "id": "fetch_issues",
                "type": "action",
                "tool": "github.list_open_issues",
                "params": {"owner": "octocat", "repository": "hello-world"},
            },
            {
                "id": "check_count",
                "type": "condition",
                "condition": {
                    "left": {"node_id": "fetch_issues", "path": "count"},
                    "operator": "gt",
                    "right": 5,
                },
            },
            {
                "id": "send_alert",
                "type": "action",
                "tool": "telegram.send_message",
                "params": {"chat_id": "12345", "message": "Alert"},
            },
        ],
        "edges": [
            {"source": "fetch_issues", "target": "check_count"},
            {"source": "check_count", "target": "send_alert", "branch": "true"},
        ],
    }
    _, val_res = validate_workflow_definition(golden_workflow, settings=settings)

    invalid_workflow = {
        "schema_version": "1.0",
        "name": "Invalid Tool Test",
        "trigger": {"type": "manual"},
        "nodes": [
            {
                "id": "bad",
                "type": "action",
                "tool": "invented.tool",
                "params": {},
            }
        ],
        "edges": [],
    }
    _, invalid_res = validate_workflow_definition(invalid_workflow, settings=settings)

    print(f"Dataset cases loaded: {len(cases)}")
    print(f"Golden semantic validity: {val_res.valid}")
    print(f"Invalid workflow rejected: {not invalid_res.valid}")
    return 0 if (len(cases) >= 30 and val_res.valid and not invalid_res.valid) else 1


async def run_live_eval() -> int:
    """Run opt-in live evaluation against Sarvam LLM."""
    settings = Settings()
    if settings.sarvam_api_key is None:
        print("SARVAM_API_KEY is not set; skipping live evaluation.")
        return 1

    cases: list[dict[str, Any]] = json.loads(DATASET_PATH.read_text(encoding="utf-8"))
    http_client = SarvamHttpClient(settings)
    llm_client = SarvamLLMClient(http_client=http_client, settings=settings)
    compiler = WorkflowCompiler(llm_client=llm_client, settings=settings)

    total = len(cases)
    status_matches = 0
    tool_matches = 0
    trigger_matches = 0
    latencies_ms: list[float] = []

    try:
        for case in cases:
            start = time.perf_counter()
            result = await compiler.compile_workflow(
                CompileRequest(
                    instruction=case["instruction"],
                    language_code=case["language"],
                    timezone=case["timezone"],
                )
            )
            latencies_ms.append((time.perf_counter() - start) * 1000)
            if result.status == case["expected_status"]:
                status_matches += 1
            if result.status == "compiled":
                used_tools = {
                    node.tool for node in result.workflow.nodes if node.type == "action"
                }
                if set(case["expected_tools"]).issubset(used_tools):
                    tool_matches += 1
                if result.workflow.trigger.type == case["expected_trigger"]:
                    trigger_matches += 1
    finally:
        await http_client.aclose()

    avg_latency = sum(latencies_ms) / len(latencies_ms) if latencies_ms else 0.0
    print(f"Total cases: {total}")
    print(f"Status accuracy: {status_matches}/{total}")
    print(f"Tool selection matches (compiled): {tool_matches}")
    print(f"Trigger extraction matches (compiled): {trigger_matches}")
    print(f"Average latency: {avg_latency:.1f} ms")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Voice2Action Compiler Evaluation")
    parser.add_argument("--mode", choices=["offline", "live"], default="offline")
    args = parser.parse_args()
    if args.mode == "offline":
        return run_offline_check()
    return asyncio.run(run_live_eval())


if __name__ == "__main__":
    raise SystemExit(main())
