"""Voice runtime policy for secondary AI backends.

Home Assistant writes are only permitted through ha_native.call_service or
the native local conversation agent. Generic LLM/MCP fallbacks are read-only.
"""

def allow_tool(tool):
    name = getattr(tool, "name", None)
    if not isinstance(name, str) or name == "ha_call_service":
        return False
    annotations = getattr(tool, "annotations", None)
    return getattr(annotations, "readOnlyHint", False) is True


def filter_tools(tools):
    return [tool for tool in tools if allow_tool(tool)]


def allow_call(name, tool):
    return isinstance(name, str) and name == getattr(tool, "name", None) and allow_tool(tool)
