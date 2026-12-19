"""Deployment configuration tests: compose file, Dockerfile hygiene, env example completeness."""

from __future__ import annotations

import re
from pathlib import Path

import yaml

from app.core.config import Settings

ROOT = Path(__file__).resolve().parents[2]
SECRET_PATTERN = re.compile(r"(sk-[A-Za-z0-9]{20,}|AKIA[0-9A-Z]{16}|ghp_[A-Za-z0-9]{30,})")


def _compose() -> dict:
    return yaml.safe_load((ROOT / "docker-compose.yml").read_text(encoding="utf-8"))


def test_docker_compose_parses_and_has_the_four_services():
    services = _compose()["services"]
    assert {"frontend", "backend", "redis", "qdrant"} <= set(services)
    assert services["backend"]["build"]["dockerfile"] == "backend/Dockerfile"
    assert services["backend"]["build"]["context"] == "."


def test_every_service_has_a_healthcheck_and_restarts():
    services = _compose()["services"]
    for name in ("frontend", "backend", "redis", "qdrant"):
        assert "healthcheck" in services[name], name
        assert services[name]["healthcheck"]["test"], name
        assert services[name].get("restart") == "unless-stopped", name


def test_compose_wires_the_project_3_ports_and_dependencies():
    services = _compose()["services"]
    # Host ports are overridable (REDIS_PORT/QDRANT_PORT/... ) so all three projects can run
    # at once, but the defaults must still be Project 3's ports and the container ports fixed.
    assert services["backend"]["ports"] == ["${BACKEND_PORT:-8002}:8002"]
    assert services["frontend"]["ports"] == ["${FRONTEND_PORT:-3002}:3002"]
    for service, default in (("redis", 6381), ("qdrant", 6337)):
        mapping = services[service]["ports"][0]
        assert mapping.endswith(f":{6379 if service == 'redis' else 6333}")
        assert str(default) in mapping
    assert set(services["backend"]["depends_on"]) == {"redis", "qdrant"}
    assert services["backend"]["depends_on"]["redis"]["condition"] == "service_healthy"
    assert services["frontend"]["depends_on"]["backend"]["condition"] == "service_healthy"

    env = services["backend"]["environment"]
    assert env["REDIS_URL"] == "redis://redis:6379/0"
    assert env["VECTOR_STORE"] == "qdrant"
    assert env["QDRANT_URL"] == "http://qdrant:6333"
    assert env["CORS_ORIGINS"] == "http://localhost:3002"
    assert env["CRM_MODE"] == env["EMAIL_MODE"] == env["CALENDAR_MODE"] == "mock"


def test_compose_persists_state_in_named_volumes():
    compose = _compose()
    assert {"backend_data", "redis_data", "qdrant_data"} <= set(compose["volumes"])
    assert "backend_data:/app/data" in compose["services"]["backend"]["volumes"]


def test_backend_dockerfile_is_multi_stage_non_root_and_health_checked():
    text = (ROOT / "backend" / "Dockerfile").read_text(encoding="utf-8")
    assert text.count("FROM ") >= 2, "multi-stage build expected"
    assert "HEALTHCHECK" in text
    assert re.search(r"^USER\s+app\s*$", text, re.M), "non-root user expected"
    assert "PYTHONPATH=/app:/app/backend" in text
    assert "EXPOSE 8002" in text
    assert "--port" in text and "8002" in text
    assert "uvicorn" in text


def test_dockerignore_keeps_secrets_and_junk_out_of_the_image():
    ignored = (ROOT / ".dockerignore").read_text(encoding="utf-8").splitlines()
    for entry in (".env", ".venv", "__pycache__", "data/", "frontend/node_modules"):
        assert entry in ignored, entry


def test_env_example_covers_every_setting():
    example = (ROOT / ".env.example").read_text(encoding="utf-8")
    keys = {line.split("=", 1)[0].strip().lstrip("#").strip() for line in example.splitlines() if "=" in line}
    missing = [name.upper() for name in Settings.model_fields if name.upper() not in keys]
    assert not missing, f".env.example is missing: {missing}"


def test_no_real_secrets_are_committed():
    for name in (".env.example", "docker-compose.yml", "backend/Dockerfile", "Makefile"):
        text = (ROOT / name).read_text(encoding="utf-8")
        assert not SECRET_PATTERN.search(text), f"real-looking secret in {name}"


def test_no_env_file_is_committed():
    env_file = ROOT / ".env"
    if env_file.exists():
        gitignore = (ROOT.parent / ".gitignore").read_text(encoding="utf-8")
        assert ".env" in gitignore


def test_the_offline_defaults_are_safe():
    """A fresh checkout must run with no keys and touch nothing external."""
    defaults = Settings(_env_file=None)
    assert defaults.demo_mode is True
    assert defaults.llm_provider == "fake" and defaults.embedding_provider == "fake"
    assert defaults.vector_store == "memory"
    assert defaults.crm_mode == defaults.email_mode == defaults.calendar_mode == "mock"
    assert defaults.database_url.startswith("sqlite")
    assert defaults.approval_required_send_email is True
    assert defaults.approval_required_crm_update is True
    assert defaults.approval_required_create_meeting is True
    assert defaults.checkpoint_db_path.endswith(".db"), "paused workflows must survive a restart"
