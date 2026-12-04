"""One caller-scheduled RL step. The example itself opens no connection."""

from time import monotonic

if __package__:
    from .low_startup import wait_for_low_state
else:
    from low_startup import wait_for_low_state


def initialize(go1, *, enable_motion=False, request_telemetry=False, timeout=1.0):
    """Call once before scheduling steps. Passive waiting is allowed."""
    if request_telemetry and not enable_motion:
        raise PermissionError("Explicit operator consent required for startup")
    return wait_for_low_state(go1, request_telemetry=request_telemetry, timeout=timeout)


def step(go1, policy, *, enable_motion=False, stats=None):
    """policy(state) returns 12 Free-Dog motorCmd values in SDK order."""
    if not enable_motion:
        raise PermissionError("Explicit operator consent required before sending")
    observed_at = monotonic()
    state = go1.read_telemetry()
    if state is None:
        return None
    targets = policy(state)
    if stats is not None:
        return stats.send(go1, targets, command_at=observed_at)
    return go1.send_safe(targets, command_at=observed_at)
