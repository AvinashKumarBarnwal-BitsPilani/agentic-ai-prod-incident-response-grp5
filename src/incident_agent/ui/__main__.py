"""python -m incident_agent.ui [--host 127.0.0.1] [--port 7860]"""
import argparse


def main() -> None:
    parser = argparse.ArgumentParser(prog="incident_agent.ui", description="Open the incident agent in a browser")
    parser.add_argument("--host", default="127.0.0.1", help="only this machine by default")
    parser.add_argument("--port", type=int, default=7860)
    args = parser.parse_args()

    from incident_agent.ui.app import build_app     # Gradio is slow to import; keep --help fast
    build_app().launch(server_name=args.host, server_port=args.port)


if __name__ == "__main__":
    main()
