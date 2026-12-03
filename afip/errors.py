"""Errors that map to the run results in R14. Messages never include secrets."""


class AfipError(Exception):
    """Base class. Each subclass names the run result it stands for."""


class ConfigError(AfipError):
    def __init__(self, variable: str):
        self.variable = variable
        super().__init__(f"Missing required environment variable: {variable}")


class IngestionError(AfipError):
    """The PDF could not be read (result ingestion_error, exit 4)."""


class ClaudeError(AfipError):
    """The model call failed or its reply was unusable (result claude_error, exit 5)."""

    def __init__(self, reason: str):
        self.reason = reason
        super().__init__(f"Claude call failed: {reason}")


class OutputWriteError(AfipError):
    """An output or audit file could not be written (result output_write_failed, exit 6)."""
