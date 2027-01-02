"""CLI entry point (Roadmap 4.9). Owner: M1.

    python -m incident_agent ingest
    python -m incident_agent run --incident INC-01
    python -m incident_agent run --all --auto-approve-as "Priya Sharma"
"""
import argparse
import json
import sys
import time
from pathlib import Path

INCIDENTS = Path("data/incidents")


# Show the proposed fix and ask the user to approve it
def ask_in_terminal(request: dict) -> dict:
    print(f"\n--- Approval needed: {request['incident_id']} ({request['service']}) ---")
    print(f"Root cause: {request['root_cause']}")
    print(f"Fix:        {request['action']} {request['params'] or ''} ({request['risk']} risk)")
    print(f"            {request['summary']}")
    for number, step in enumerate(request["steps"], 1):
        print(f"            {number}. {step}")
    print(f"Sources:    {', '.join(request['sources'])}")
    print(f"Approvers:  {', '.join(request['approvers'])}")
    try:
        approved = input("Approve this fix? [y/N] ").strip().lower() in ("y", "yes")
        name = input("Your full name: ").strip()
    except EOFError:
        return {"approved": False, "comment": "No answer"}
    return {"approved": approved, "approved_by": name or None}


# Run the chosen incidents one by one and print their reports
def run(incident_ids: list[str], auto_approve_as: str | None) -> int:
    from incident_agent.components import stubs
    from incident_agent.config import settings
    from incident_agent.workflow import run_incident

    if stubs:
        print(f"Using stand-ins for: {', '.join(stubs)}")
    failed = 0
    for incident_id in incident_ids:
        path = INCIDENTS / incident_id / "alert.json"
        if not path.is_file():
            print(f"{incident_id}: {path} not found. Run this from the project folder.", file=sys.stderr)
            failed += 1
            continue
        print(f"\nInvestigating {incident_id}...")
        started = time.monotonic()
        try:
            state = run_incident(json.loads(path.read_text(encoding="utf-8")), auto_approve_as,
                                 None if auto_approve_as else ask_in_terminal)
        except Exception as error:
            print(f"{incident_id} failed: {type(error).__name__}: {error}", file=sys.stderr)
            failed += 1
            continue
        print(f"\n{state['final_report']}")
        print(f"Finished in {time.monotonic() - started:.0f} s. "
              f"Audit log: {Path(settings.audit_dir) / state['run_id']}.jsonl")
    return 1 if failed else 0


# Read the command line and start the right command
def main() -> int:
    parser = argparse.ArgumentParser(prog="incident_agent")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("ingest", help="Build the knowledge-base vector index (M2)")
    command = sub.add_parser("run", help="Run the agent on seeded incidents")
    target = command.add_mutually_exclusive_group(required=True)
    target.add_argument("--incident", help="e.g. INC-01")
    target.add_argument("--all", action="store_true")
    command.add_argument("--auto-approve-as", metavar="NAME",
                         help="Eval only: approve as this named approver (still audited)")
    args = parser.parse_args()
    for stream in (sys.stdout, sys.stderr):     # Windows consoles may not use UTF-8
        stream.reconfigure(encoding="utf-8", errors="replace")

    if args.command == "ingest":
        from incident_agent.rag import ingest
        print(f"Indexed {ingest()} chunks")
        return 0
    ids = sorted(p.name for p in INCIDENTS.glob("INC-*")) if args.all else [args.incident]
    return run(ids, args.auto_approve_as)


if __name__ == "__main__":
    sys.exit(main())
