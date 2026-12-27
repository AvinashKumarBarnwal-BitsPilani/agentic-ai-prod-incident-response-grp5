"""Expand symptoms without assuming a cause or reading incident answers."""
import re

TERMS = {
    r"slow|latency|lag\w*|sluggish": ("high p99 latency", "slow requests and query performance"),
    r"oom\w*|restart\w*|crash\w*": ("pod restarts", "memory pressure OOMKilled"),
    r"tls|ssl|cert\w*|handshake": ("TLS handshake", "certificate expiry and renewal"),
    r"429|throttl\w*": ("429 rate limit", "request quota configuration"),
    r"timeout\w*|timing out": ("request timeout", "connection waits"),
    r"disk|space|storage": ("disk capacity", "volume usage and log rotation"),
    r"5xx|500": ("server errors", "5xx error rate spike"),
    r"4xx|reject\w*": ("client errors", "4xx request rejection"),
}


def rewrite(query: str, service: str, attempt: int) -> str:
    terms = [values[attempt - 1] for pattern, values in TERMS.items()
             if re.search(rf"\b(?:{pattern})\b", query, re.I)]
    context = "symptoms" if attempt == 1 else "diagnosis and recovery"
    return " ".join([service, context, *terms, query]).strip()
