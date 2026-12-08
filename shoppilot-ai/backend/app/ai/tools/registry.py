"""Default tool registry wiring for the platform."""

from __future__ import annotations

from typing import Any

from app.ai.tools.base_tool import ToolRegistry
from app.ai.tools.magento import (
    MagentoCategorySearchTool,
    MagentoInventoryCheckTool,
    MagentoOrderCancelTool,
    MagentoOrderGetTool,
    MagentoOrderListTool,
    MagentoProductGetTool,
    MagentoProductSearchTool,
    MagentoRefundTool,
    MagentoReturnCreateTool,
    MagentoStoreConfigTool,
)
from app.ai.tools.rag import KbRetrieveTool
from app.ai.tools.ticketing import CreateTicketTool, SummarizeConversationTool

#: All platform tools (single source of truth for the registry + settings UI).
ALL_TOOLS: tuple[Any, ...] = (
    CreateTicketTool(),
    SummarizeConversationTool(),
    KbRetrieveTool(),
    MagentoOrderGetTool(),
    MagentoOrderListTool(),
    MagentoOrderCancelTool(),
    MagentoRefundTool(),
    MagentoReturnCreateTool(),
    MagentoProductSearchTool(),
    MagentoProductGetTool(),
    MagentoCategorySearchTool(),
    MagentoInventoryCheckTool(),
    MagentoStoreConfigTool(),
)


def build_default_registry() -> ToolRegistry:
    """Construct the registry with all platform tools."""
    registry = ToolRegistry()
    for tool in ALL_TOOLS:
        registry.register(tool)
    return registry


def describe_tools() -> list[dict[str, Any]]:
    """Metadata for the tool-settings UI (name, description, REST endpoints)."""
    return [
        {
            "name": tool.name,
            "description": tool.description,
            "requires_confirmation": tool.requires_confirmation,
            "timeout_seconds": tool.timeout_seconds,
            "rest_endpoints": list(getattr(tool, "rest_endpoints", ())),
        }
        for tool in ALL_TOOLS
    ]


def build_registry_for_tenant(
    disabled: set[str],
    custom_tools: list[Any] | None = None,
) -> ToolRegistry:
    """Built-in tools (minus tenant-disabled) + tenant-defined custom tools."""
    registry = ToolRegistry()
    for tool in ALL_TOOLS:
        if tool.name not in disabled:
            registry.register(tool)
    for tool in custom_tools or []:
        registry.register(tool)
    return registry
