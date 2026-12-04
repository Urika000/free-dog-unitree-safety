"""One caller-scheduled RL step. The example itself opens no connection."""

from time import monotonic


def step(go1, policy, *, enable_motion=False):
    """policy(state) returns 12 Free-Dog motorCmd values in SDK order."""
    if not enable_motion:
        raise PermissionError("Explicit operator consent required before sending")
    observed_at = monotonic()
    state = go1.read_telemetry()
    if state is None:
        return None
    targets = policy(state)
    return go1.send_safe(targets, command_at=observed_at)
