import os
import subprocess
import sys
from pathlib import Path

import yaml


ROOT = Path(__file__).resolve().parents[1]


def test_compose_keeps_database_private_and_api_bound_to_localhost():
    config = yaml.safe_load((ROOT / "docker-compose.yml").read_text())
    assert "ports" not in config["services"]["db"]
    assert config["services"]["api"]["ports"] == ["${API_BIND:-127.0.0.1}:8000:8000"]
    assert config["services"]["api"]["depends_on"]["db"]["condition"] == "service_healthy"
    assert "postgres_data" in config["volumes"]


def test_container_entrypoint_refuses_to_start_without_access_token():
    env = os.environ.copy()
    env.pop("API_ACCESS_TOKEN", None)
    result = subprocess.run(
        [sys.executable, str(ROOT / "scripts/container-entrypoint.py")],
        cwd=ROOT, env=env, capture_output=True, text=True, timeout=10,
    )
    assert result.returncode == 2
    assert "API_ACCESS_TOKEN is required" in result.stderr


def test_container_entrypoint_rejects_short_access_token():
    env = os.environ.copy()
    env["API_ACCESS_TOKEN"] = "too-short"
    result = subprocess.run(
        [sys.executable, str(ROOT / "scripts/container-entrypoint.py")],
        cwd=ROOT, env=env, capture_output=True, text=True, timeout=10,
    )
    assert result.returncode == 2
    assert "at least 32 characters" in result.stderr
