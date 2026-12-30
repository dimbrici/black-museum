"""Turns final states into messages; plug ``Outbox.on_final`` into a tracker."""


class Outbox:
    def __init__(self):
        self.messages = []

    def on_final(self, job_id, state):
        self.messages.append(f"job {job_id} {state}")

    def drain(self):
        """Return the pending messages and forget them."""
        out, self.messages = self.messages, []
        return out


def fan_out(*callbacks):
    """One ``on_final`` that calls each of ``callbacks`` in turn."""
    def on_final(job_id, state):
        for callback in callbacks:
            callback(job_id, state)
    return on_final
