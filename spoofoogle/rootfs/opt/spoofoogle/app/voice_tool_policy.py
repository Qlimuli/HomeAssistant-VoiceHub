"""Allowlist for tools available to the general AI fallback.

Device writes are exclusively handled by Home Assistant's local Assist route
or by the native Voice Hub service dispatcher. The fallback can only inspect
HA state and read the control skill guide.
"""

READ_ONLY_TOOLS = frozenset({
    "ha_search",
    "ha_get_state",
    "ha_list_floors_areas",
    "ha_get_skill_guide",
})


def allow_tool(tool):
    name = getattr(tool, "name", None)
    return isinstance(name, str) and name in READ_ONLY_TOOLS


def filter_tools(tools):
    return [tool for tool in tools if allow_tool(tool)]


def allow_call(name, tool):
    return isinstance(name, str) and name == getattr(tool, "name", None) and name in READ_ONLY_TOOLS
