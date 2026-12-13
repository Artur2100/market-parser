"""Run deterministic analysis agents against stored snapshots."""
import argparse
import json
from sqlalchemy.orm import Session

from app.db.database import make_engine
from app.agents.registry import AGENTS
from app.agents.engine import run_agent, run_enabled_agents


def main() -> None:
    parser = argparse.ArgumentParser(description="Run stored-data analytics agents.")
    parser.add_argument("--agent", choices=tuple(AGENTS), help="Run one specialist; default runs all enabled agents.")
    parser.add_argument("--product-key", help="Limit analysis to one tracked product.")
    args = parser.parse_args()
    engine = make_engine()
    try:
        with Session(engine) as session:
            if args.agent:
                reports = [run_agent(session, args.agent, product_key=args.product_key)]
            else:
                reports = run_enabled_agents(session, product_key=args.product_key)
            session.commit()
            output = [{
                "id": report.id, "agent_id": report.agent_id,
                "title": report.title, "body": report.body,
                "evidence": report.evidence,
            } for report in reports]
            print(json.dumps({"reports_created": len(output), "reports": output}, ensure_ascii=False, indent=2))
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
