"""In-process local workflow execution runtime manager."""

import asyncio
import uuid
from collections.abc import Coroutine
from typing import Any

from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.core.logging import get_logger
from app.engine.cancellation import CancellationRegistry
from app.engine.executor import WorkflowExecutor
from app.tools.registry import ToolRegistry

logger = get_logger(__name__)


class LocalExecutionManager:
    """Manages bounded in-process background workflow run tasks."""

    def __init__(
        self,
        *,
        session_factory: sessionmaker[Session],
        registry: ToolRegistry,
        settings: Settings,
    ) -> None:
        self._session_factory = session_factory
        self._registry = registry
        self._settings = settings
        self._semaphore = asyncio.Semaphore(settings.engine_max_concurrent_runs)
        self._tasks: dict[uuid.UUID, asyncio.Task[None]] = {}
        self.cancellations = CancellationRegistry()

    def active_count(self) -> int:
        """Return number of currently tracked background run tasks."""
        return len(self._tasks)

    def submit_run(
        self,
        run_id: uuid.UUID,
        *,
        verified_integrations: dict[str, bool] | None = None,
    ) -> asyncio.Task[None]:
        """Schedule a workflow run on the current event loop with bounded concurrency."""
        if run_id in self._tasks:
            return self._tasks[run_id]

        executor = WorkflowExecutor(
            session_factory=self._session_factory,
            registry=self._registry,
            settings=self._settings,
            cancellation_registry=self.cancellations,
            verified_integrations=verified_integrations,
        )

        async def _guarded() -> None:
            async with self._semaphore:
                await executor.execute_run(run_id)

        coro: Coroutine[Any, Any, None] = _guarded()
        task = asyncio.create_task(coro, name=f"workflow-run-{run_id}")
        self._tasks[run_id] = task

        def _on_done(finished: asyncio.Task[None]) -> None:
            self._tasks.pop(run_id, None)
            if not finished.cancelled():
                exc = finished.exception()
                if exc is not None:
                    logger.error(
                        "Background workflow task failed",
                        extra={"extra_data": {"run_id": str(run_id), "error": str(exc)}},
                    )

        task.add_done_callback(_on_done)
        return task

    def request_cancel(self, run_id: uuid.UUID) -> bool:
        """Request cooperative cancellation for a running task."""
        return self.cancellations.request_cancel(run_id)

    async def shutdown(self, timeout_seconds: float = 5.0) -> None:
        """Gracefully cancel and await any remaining background tasks on shutdown."""
        if not self._tasks:
            return
        tasks = list(self._tasks.values())
        for run_id in list(self._tasks.keys()):
            self.cancellations.request_cancel(run_id)
        for task in tasks:
            task.cancel()
        await asyncio.wait(tasks, timeout=timeout_seconds)
        self._tasks.clear()
