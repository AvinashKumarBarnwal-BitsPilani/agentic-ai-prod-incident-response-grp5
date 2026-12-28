"""The UI app builds without launching a server or calling the LLM."""
import gradio as gr

from incident_agent.ui.app import TITLE, build_app


def test_app_builds():
    app = build_app()
    assert isinstance(app, gr.Blocks)
    assert app.title == TITLE
