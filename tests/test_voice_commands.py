import sys
import tempfile
import unittest
import os
from pathlib import Path
from unittest.mock import patch

APP = Path(__file__).resolve().parents[1] / "spoofoogle/rootfs/opt/spoofoogle/app"
sys.path.insert(0, str(APP))
import voice_commands


class VoiceCommandTests(unittest.TestCase):
    def test_normalization_matches_umlauts(self):
        self.assertEqual(voice_commands._norm("Licht im Wohnzimmer AUS"), "licht im wohnzimmer aus")
        self.assertEqual(voice_commands._norm("Küche"), "kuche")

    def test_rejects_duplicate_phrases(self):
        with self.assertRaises(ValueError):
            voice_commands._validate([
                {"phrase": "Licht an", "entity_id": "light.kueche", "service": "turn_on"},
                {"phrase": "Licht AN", "entity_id": "light.wohnzimmer", "service": "turn_on"},
            ])

    def test_rejects_unsupported_service_for_domain(self):
        with self.assertRaises(ValueError):
            voice_commands._validate([
                {"phrase": "Sauger heim", "entity_id": "vacuum.sauger", "service": "turn_on"}
            ])

    def test_rejects_malformed_entity_id(self):
        with self.assertRaises(ValueError):
            voice_commands._validate([
                {"phrase": "Licht an", "entity_id": "light.kueche;turn_off", "service": "turn_on"}
            ])

    def test_exact_phrase_dispatches_allowlisted_entity(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder) / "app"
            root.mkdir()
            data_dir = Path(folder) / "persistent"
            data_dir.mkdir()
            path = data_dir / "voice_commands.json"
            path.write_text('[{"phrase":"Staubsauger heimfahren","entity_id":"vacuum.bad","service":"return_to_base","enabled":true,"area":"Bad"}]', encoding="utf-8")
            with patch.dict(os.environ, {"SPOOFOOGLE_DATA_DIR": str(data_dir)}), \
                 patch("ha_native._load_permissions", return_value={"entity_ids": ["vacuum.bad"]}), \
                 patch("ha_native.call_service") as call:
                result = voice_commands.handle("Staubsauger heimfahren", root)
            self.assertEqual(result, "Befehl ausgeführt.")
            call.assert_called_once_with({"entity_id": "vacuum.bad", "service": "return_to_base", "service_data": {}})

    def test_nonmatching_phrase_falls_through(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder) / "app"
            root.mkdir()
            data_dir = Path(folder) / "persistent"
            data_dir.mkdir()
            with patch.dict(os.environ, {"SPOOFOOGLE_DATA_DIR": str(data_dir)}):
                self.assertIsNone(voice_commands.handle("Licht an", root))


if __name__ == "__main__":
    unittest.main()
