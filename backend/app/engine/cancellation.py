"""In-process cooperative cancellation registry for active workflow runs."""

import asyncio
import uuid


class CancellationRegistry:
    """Tracks per-run asyncio.Event instances for cooperative cancellation."""

    def __init__(self) -> None:
        self._events: dict[uuid.UUID, asyncio.Event] = {}

    def register(self, run_id: uuid.UUID) -> asyncio.Event:
        """Create and register a cancellation event for run_id."""
        event = asyncio.Event()
        self._events[run_id] = event
        return event

    def request_cancel(self, run_id: uuid.UUID) -> bool:
        """Signal cooperative cancellation for an active run if registered."""
        event = self._events.get(run_id)
        if event is None:
            return False
        event.set()
        return True

    def unregister(self, run_id: uuid.UUID) -> None:
        """Remove cancellation event after run reaches a terminal state."""
        self._events.pop(run_id, None)
