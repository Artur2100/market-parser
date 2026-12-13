"""Registry for the 12 configured business-analysis agents.

This first version is deterministic and evidence-first: it does not call an LLM
or invent missing MPSTATS fields. LLM orchestration can be added behind this
registry after real payload schemas have been verified.
"""
from pathlib import Path
import yaml

CONFIG_PATH = Path(__file__).resolve().parents[2] / "config" / "agents.yaml"


def load_agents(path: str | Path = CONFIG_PATH) -> dict[str, dict]:
    raw = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
    agents = raw.get("agents")
    if not isinstance(agents, list):
        raise ValueError("config/agents.yaml must contain an agents list")
    result = {}
    for item in agents:
        agent_id = str(item.get("id", "")).strip()
        if not agent_id or agent_id in result:
            raise ValueError("agent IDs must be non-empty and unique")
        result[agent_id] = {
            "id": agent_id,
            "name": str(item.get("name", agent_id)),
            "role": str(item.get("role", "")),
            "enabled": bool(item.get("enabled", False)),
        }
    return result


AGENTS = load_agents()
