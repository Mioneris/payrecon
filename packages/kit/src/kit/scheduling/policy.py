"""Retry policy of scheduled actions, shared by the broker (``ack_wait``) and the retry middleware (pauses)."""

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class TaskRetryPolicy:
    # Pause before the 2nd, 3rd, ... attempt; one more attempt than pauses, then the action is given up.
    delays_s: tuple[float, ...] = (1.0, 5.0, 30.0)
    # The server redelivers a task nobody acknowledged after this long (the worker died). It must exceed the longest
    # pause plus the longest run of an action, or the original would be redelivered while its retry is pending.
    ack_wait_s: float = 120.0

    @property
    def max_attempts(self) -> int:
        return len(self.delays_s) + 1
