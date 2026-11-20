"""Offline stand-in for the Claude client. Returns a canned reply or raises."""


class FakeClaude:
    def __init__(self, reply=None, error=None):
        self._reply = reply
        self._error = error
        self.prompts = []

    def propose(self, prompt):
        self.prompts.append(prompt)
        if self._error is not None:
            raise self._error
        return self._reply
