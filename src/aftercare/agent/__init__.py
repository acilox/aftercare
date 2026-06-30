"""Agent subsystem: a custom, inspectable loop (no framework)."""

from aftercare.agent.context import CaseContext
from aftercare.agent.loop import build_case_scope
from aftercare.agent.runner import resolve_case

__all__ = ["CaseContext", "build_case_scope", "resolve_case"]
