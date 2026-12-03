"""BR-008 / R12: fail fast on missing configuration. No default model."""
from dataclasses import dataclass

from afip.errors import ConfigError


class Secret:
    """Holds a value that must never be printed. Compares equal to its text."""

    __slots__ = ("_value",)

    def __init__(self, value: str):
        self._value = value

    def get(self) -> str:
        return self._value

    def __eq__(self, other):
        return isinstance(other, str) and other == self._value

    def __hash__(self):
        return hash(self._value)

    def __repr__(self) -> str:
        return "<redacted>"

    __str__ = __repr__


@dataclass(frozen=True)
class Config:
    api_key: Secret
    model: str

    def __repr__(self) -> str:  # never show the key
        return f"Config(api_key=<redacted>, model={self.model!r})"


def load_config(environ) -> Config:
    key = environ.get("ANTHROPIC_API_KEY", "")
    if not key:
        raise ConfigError("ANTHROPIC_API_KEY")
    model = environ.get("AFIP_MODEL", "")
    if not model:
        raise ConfigError("AFIP_MODEL")
    return Config(api_key=Secret(key), model=model)
