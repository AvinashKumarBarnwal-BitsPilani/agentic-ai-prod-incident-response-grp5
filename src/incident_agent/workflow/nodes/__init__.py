"""One function per workflow node: (state: IncidentState) -> dict of state updates. Owner: M1."""
from contracts.state import IncidentState


def triage(state: IncidentState) -> dict: raise NotImplementedError
def gather_evidence(state: IncidentState) -> dict: raise NotImplementedError
def form_hypothesis(state: IncidentState) -> dict: raise NotImplementedError
def verify(state: IncidentState) -> dict: raise NotImplementedError
def propose_fix(state: IncidentState) -> dict: raise NotImplementedError
def human_approval(state: IncidentState) -> dict: raise NotImplementedError
def execute(state: IncidentState) -> dict: raise NotImplementedError
def draft_postmortem(state: IncidentState) -> dict: raise NotImplementedError
