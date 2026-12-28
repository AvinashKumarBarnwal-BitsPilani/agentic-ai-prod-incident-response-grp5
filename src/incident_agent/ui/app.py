"""Gradio layout and event wiring. Owner: M3.

Step 1 placeholder: a page that proves Gradio runs. The real screen comes in Step 4.
"""
import gradio as gr

TITLE = "Incident Response Assistant"


def build_app() -> gr.Blocks:
    with gr.Blocks(title=TITLE) as app:
        gr.Markdown(f"# {TITLE}\n\nGroup 5, Agentic AI. The UI is being built step by step.")
    return app
