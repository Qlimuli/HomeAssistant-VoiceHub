import sys
import unittest
from pathlib import Path
from types import SimpleNamespace, ModuleType

APP = Path(__file__).resolve().parents[1] / "spoofoogle/rootfs/opt/spoofoogle/app"
sys.path.insert(0, str(APP))

panel_data = ModuleType("panel_data")
panel_data.ROOT = Path("/tmp/voice-hub-test")
panel_data.atomic_json = lambda *args, **kwargs: None
panel_data.read_json = lambda *args, **kwargs: {}
sys.modules.setdefault("panel_data", panel_data)
from panel_server import Handler


class Headers(dict):
    def get(self, key, default=""):
        return super().get(key, default)


class IngressAccessTests(unittest.TestCase):
    def request(self, peer, headers=None, path="/"):
        request = SimpleNamespace(
            client_address=(peer, 12345),
            headers=Headers(headers or {}),
            path=path,
        )
        request.ingress_request = lambda: Handler.ingress_request(request)
        return request

    def test_supervisor_ingress_with_forwarded_prefix_is_trusted(self):
        request = self.request("172.30.32.2", {
            "X-Forwarded-Prefix": "/api/hassio_ingress/random-token"
        })
        self.assertTrue(Handler.ingress_request(request))

    def test_supervisor_ingress_accepts_legacy_header(self):
        request = self.request("172.30.32.2", {
            "X-Ingress-Path": "/api/hassio_ingress/random-token"
        })
        self.assertTrue(Handler.ingress_request(request))

    def test_lan_client_cannot_spoof_ingress_header(self):
        request = self.request("192.168.178.20", {
            "X-Ingress-Path": "/api/hassio_ingress/random-token"
        })
        self.assertFalse(Handler.ingress_request(request))
        self.assertFalse(Handler.allowed(request))

    def test_other_addon_cannot_spoof_ingress_header(self):
        request = self.request("172.30.33.10", {
            "X-Forwarded-Prefix": "/api/hassio_ingress/random-token"
        })
        self.assertFalse(Handler.ingress_request(request))

    def test_loopback_only_allows_health_endpoint(self):
        allowed = self.request("127.0.0.1", path="/api/health")
        denied = self.request("127.0.0.1", path="/")
        self.assertTrue(Handler.allowed(allowed))
        self.assertFalse(Handler.allowed(denied))


    def test_run_script_uses_absolute_python_path_for_ingress_lookup_after_app_cd(self):
        script = (Path(__file__).resolve().parents[1] / "spoofoogle/rootfs/run.sh").read_text(encoding="utf-8")
        self.assertIn('cd /opt/spoofoogle/app', script)
        self.assertIn('PYTHON=/opt/spoofoogle/.venv/bin/python', script)
        self.assertLess(script.index('PYTHON=/opt/spoofoogle/.venv/bin/python'), script.index('cd /opt/spoofoogle/app'))
        self.assertIn('INGRESS_PORT=$(${PYTHON} - <<\\'PY\\'', script)
        self.assertNotIn('INGRESS_PORT=$(.venv/bin/python', script)


if __name__ == "__main__":
    unittest.main()
