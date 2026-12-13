"""Provider-neutral, read-only AI agent services for WellSenseIQ."""

from app.services.ai.providers import ProviderError, ProviderReply, get_provider

AGENT_PROMPT_VERSION = "read-tool-planner-v1"
TOOL_CATALOG_VERSION = "semantic-tools-v1"

__all__ = [
    "AGENT_PROMPT_VERSION",
    "TOOL_CATALOG_VERSION",
    "ProviderError",
    "ProviderReply",
    "get_provider",
]
