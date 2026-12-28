"""python -m incident_agent.ui [--host 127.0.0.1] [--port 7860] [--approval-timeout 600]"""
import argparse


def _positive(text: str) -> float:
    value = float(text)
    if value <= 0:
        raise argparse.ArgumentTypeError("must be more than 0 seconds")
    return value


def main() -> None:
    parser = argparse.ArgumentParser(prog="incident_agent.ui", description="Open the incident agent in a browser")
    parser.add_argument("--host", default="127.0.0.1", help="only this machine by default")
    parser.add_argument("--port", type=int, default=7860)
    parser.add_argument("--approval-timeout", type=_positive, default=600, metavar="SECONDS",
                        help="with no answer by then the fix is rejected (default 600)")
    args = parser.parse_args()

    import gradio as gr                              # slow to import; keep --help fast

    from incident_agent.ui.app import CSS, Controller, build_app
    from incident_agent.ui.session import RunSession
    controller = Controller(RunSession(approval_timeout_s=args.approval_timeout))
    build_app(controller).launch(server_name=args.host, server_port=args.port,
                                 theme=gr.themes.Soft(), css=CSS)


if __name__ == "__main__":
    main()
