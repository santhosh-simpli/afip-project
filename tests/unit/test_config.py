import pytest

from afip.config import load_config
from afip.errors import ConfigError


def test_missing_model_names_the_variable():
    with pytest.raises(ConfigError) as info:
        load_config({"ANTHROPIC_API_KEY": "sk-test-123"})
    assert info.value.variable == "AFIP_MODEL"


def test_missing_key_names_the_variable():
    with pytest.raises(ConfigError) as info:
        load_config({"AFIP_MODEL": "claude-sonnet-4-6"})
    assert info.value.variable == "ANTHROPIC_API_KEY"


def test_no_default_model_is_chosen():
    with pytest.raises(ConfigError):
        load_config({"ANTHROPIC_API_KEY": "sk-test-123"})


def test_both_present_gives_the_config():
    cfg = load_config({"ANTHROPIC_API_KEY": "sk-test-123", "AFIP_MODEL": "claude-sonnet-4-6"})
    assert cfg.model == "claude-sonnet-4-6"
    assert cfg.api_key == "sk-test-123"


def test_config_error_text_never_contains_the_key_value():
    with pytest.raises(ConfigError) as info:
        load_config({"ANTHROPIC_API_KEY": "", "AFIP_MODEL": "claude-sonnet-4-6"})
    assert "sk-" not in str(info.value)
