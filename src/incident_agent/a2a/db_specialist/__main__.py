"""Start the A2A server: python -m incident_agent.a2a.db_specialist"""
from incident_agent.a2a.db_specialist.agent import serve

if __name__ == "__main__":
    serve()
