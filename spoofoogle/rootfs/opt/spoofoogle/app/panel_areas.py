"""Home Assistant area registry access through the native Supervisor API."""
from ha_native import areas as _areas, save_area_aliases, save_area_name

def areas(client=None):
    return _areas()

def client_ready():
    return None

def tool(client, name, arguments):
    raise RuntimeError("Dieses Add-on verwendet für Raumdaten die native Home-Assistant-API.")

def save_aliases(area_id, aliases, root=None, expected=None):
    return save_area_aliases(area_id, aliases, expected=expected)

def save_name(area_id, name, expected_name, root=None, client=None):
    return save_area_name(area_id, name, expected_name)
