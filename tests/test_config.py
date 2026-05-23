import os
import pytest
from src.common.config import Config


class TestConfig:
    def test_load_config(self, tmp_path):
        config_file = tmp_path / "config.json"
        config_file.write_text('{"app": {"name": "test", "port": 8080}}')
        config = Config(str(config_file))
        assert config.get("app.name") == "test"
        assert config.get("app.port") == 8080

    def test_default_value(self):
        config = Config()
        assert config.get("nonexistent.key", "default") == "default"

    def test_set_value(self):
        config = Config()
        config.set("database.host", "localhost")
        assert config.get("database.host") == "localhost"

    def test_nested_set(self):
        config = Config()
        config.set("a.b.c.d", "value")
        assert config.get("a.b.c.d") == "value"

    def test_to_dict(self):
        config = Config()
        config.set("key1", "value1")
        config.set("key2", "value2")
        data = config.to_dict()
        assert data["key1"] == "value1"
        assert data["key2"] == "value2"


class TestCoerceValue:
    """Tests for the _coerce_value static method."""
    def test_coerce_int(self):
        assert Config._coerce_value("8080") == 8080
        assert Config._coerce_value("-42") == -42
        assert Config._coerce_value("0") is False  # "0" is coerced to bool False

    def test_coerce_float(self):
        assert Config._coerce_value("3.14") == 3.14
        assert Config._coerce_value("-2.5") == -2.5
        assert Config._coerce_value("1.0") == 1.0

    def test_coerce_bool_true(self):
        assert Config._coerce_value("true") is True
        assert Config._coerce_value("True") is True
        assert Config._coerce_value("yes") is True
        assert Config._coerce_value("Yes") is True
        assert Config._coerce_value("1") is True

    def test_coerce_bool_false(self):
        assert Config._coerce_value("false") is False
        assert Config._coerce_value("False") is False
        assert Config._coerce_value("no") is False
        assert Config._coerce_value("No") is False
        assert Config._coerce_value("0") is False

    def test_coerce_none(self):
        assert Config._coerce_value("none") is None
        assert Config._coerce_value("None") is None
        assert Config._coerce_value("null") is None
        assert Config._coerce_value("Null") is None
        assert Config._coerce_value("") is None

    def test_coerce_string(self):
        assert Config._coerce_value("hello") == "hello"
        assert Config._coerce_value("127.0.0.1") == "127.0.0.1"
        assert Config._coerce_value("abc123") == "abc123"


class TestEnvOverrides:
    """Tests for environment variable overrides with type coercion."""
    def test_env_override_int(self, monkeypatch):
        monkeypatch.setenv("AO_APP_PORT", "9090")
        config = Config()
        assert config.get("app.port") == 9090
        assert isinstance(config.get("app.port"), int)

    def test_env_override_float(self, monkeypatch):
        monkeypatch.setenv("AO_THRESHOLD", "0.75")
        config = Config()
        assert config.get("threshold") == 0.75
        assert isinstance(config.get("threshold"), float)

    def test_env_override_bool_true(self, monkeypatch):
        monkeypatch.setenv("AO_DEBUG", "true")
        config = Config()
        assert config.get("debug") is True

    def test_env_override_bool_false(self, monkeypatch):
        monkeypatch.setenv("AO_VERBOSE", "false")
        config = Config()
        assert config.get("verbose") is False

    def test_env_override_none(self, monkeypatch):
        monkeypatch.setenv("AO_OPTIONAL_FIELD", "none")
        config = Config()
        assert config.get("optional.field") is None

    def test_env_override_string(self, monkeypatch):
        monkeypatch.setenv("AO_APP_NAME", "my-agent")
        config = Config()
        assert config.get("app.name") == "my-agent"
        assert isinstance(config.get("app.name"), str)

    def test_env_override_nested_key(self, monkeypatch):
        monkeypatch.setenv("AO_DATABASE_MAX_CONNECTIONS", "100")
        config = Config()
        assert config.get("database.max.connections") == 100
        assert isinstance(config.get("database.max.connections"), int)

    def test_env_override_overrides_file(self, tmp_path, monkeypatch):
        config_file = tmp_path / "config.json"
        config_file.write_text('{"timeout": 30, "debug": false}')
        monkeypatch.setenv("AO_TIMEOUT", "60")
        monkeypatch.setenv("AO_DEBUG", "true")
        config = Config(str(config_file))
        assert config.get("timeout") == 60
        assert config.get("debug") is True

    def test_env_override_negative_int(self, monkeypatch):
        monkeypatch.setenv("AO_OFFSET", "-10")
        config = Config()
        assert config.get("offset") == -10

    def test_env_override_negative_float(self, monkeypatch):
        monkeypatch.setenv("AO_FACTOR", "-1.5")
        config = Config()
        assert config.get("factor") == -1.5
