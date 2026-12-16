"""
Regression tests cho AI-SEC-04B: Bảo vệ SECRET_KEY trong môi trường production
và chuẩn hóa ENVIRONMENT trong api/config.py.
"""

import importlib
import pytest

import api.config as config_mod


def test_environment_normalization():
    assert config_mod.normalize_environment("  Production ") == "production"
    assert config_mod.normalize_environment("DEVELOPMENT") == "development"
    assert config_mod.normalize_environment(None) == "development"
    assert config_mod.normalize_environment("   ") == "development"


@pytest.mark.parametrize(
    "env_val,secret_val",
    [
        ("production", None),
        ("production", ""),
        ("production", "   "),
        ("  Production ", "supersecretkeyforfinanceapp2026"),
        ("PRODUCTION", "htkdtm-nhom13-super-secret-jwt-key-2026!"),
        ("prod", "short-key-under-32-bytes"),
    ],
)
def test_production_rejects_missing_empty_default_or_short_secret_key(monkeypatch, env_val, secret_val):
    monkeypatch.setenv("ENVIRONMENT", env_val)
    if secret_val is None:
        monkeypatch.delenv("SECRET_KEY", raising=False)
    else:
        monkeypatch.setenv("SECRET_KEY", secret_val)

    with pytest.raises(RuntimeError):
        config_mod.Settings()


def test_production_fails_at_module_import_before_serving_requests(monkeypatch):
    monkeypatch.setenv("ENVIRONMENT", "Production")
    monkeypatch.setenv("SECRET_KEY", "supersecretkeyforfinanceapp2026")
    try:
        with pytest.raises(RuntimeError):
            importlib.reload(config_mod)
    finally:
        monkeypatch.setenv("ENVIRONMENT", "development")
        monkeypatch.delenv("SECRET_KEY", raising=False)
        importlib.reload(config_mod)


def test_production_accepts_strong_32_byte_secret_key(monkeypatch):
    strong_test_key = "test-prod-key-at-least-32-bytes-long-0001"
    monkeypatch.setenv("ENVIRONMENT", " Production ")
    monkeypatch.setenv("SECRET_KEY", strong_test_key)

    s = config_mod.Settings()
    assert s.ENVIRONMENT == "production"
    assert s.SECRET_KEY == strong_test_key


def test_development_and_test_remain_compatible(monkeypatch):
    for env_name in ("development", "test"):
        monkeypatch.setenv("ENVIRONMENT", env_name)
        monkeypatch.delenv("SECRET_KEY", raising=False)
        s = config_mod.Settings()
        assert s.ENVIRONMENT == env_name
        assert len(s.SECRET_KEY) > 0
