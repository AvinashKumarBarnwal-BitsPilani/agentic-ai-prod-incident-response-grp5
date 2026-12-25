"""CLI entry point (Roadmap 4.9). Owner: M1.

    python -m incident_agent ingest
    python -m incident_agent run --incident INC-01
    python -m incident_agent run --all --auto-approve-as "Priya Sharma"
"""
import argparse


def main() -> None:
    parser = argparse.ArgumentParser(prog="incident_agent")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("ingest", help="Build the knowledge-base vector index (M2)")
    run = sub.add_parser("run", help="Run the agent on seeded incidents")
    target = run.add_mutually_exclusive_group(required=True)
    target.add_argument("--incident", help="e.g. INC-01")
    target.add_argument("--all", action="store_true")
    run.add_argument("--auto-approve-as", metavar="NAME",
                     help="Eval only: approve as this named approver (still audited)")
    args = parser.parse_args()

    if args.command == "ingest":
        from incident_agent.rag import ingest
        print(f"Indexed {ingest()} chunks")
    elif args.command == "run":
        from incident_agent.workflow import run_incident
        raise NotImplementedError("TODO(M1): load alert(s) and call run_incident()")


if __name__ == "__main__":
    main()
