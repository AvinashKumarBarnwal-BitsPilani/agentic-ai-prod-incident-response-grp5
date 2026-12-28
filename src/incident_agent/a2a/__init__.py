"""A2A agents. Owner: M3."""
import os

# a2a-sdk turns on its old built-in tracing whenever OpenTelemetry is installed and warns that it is
# deprecated. We do not use it, so switch it off before any a2a module is imported. An explicit setting wins.
os.environ.setdefault("OTEL_INSTRUMENTATION_A2A_SDK_ENABLED", "false")
