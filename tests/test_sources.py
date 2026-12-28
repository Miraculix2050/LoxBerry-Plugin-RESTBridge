import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import bridge as b


class Sources(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        path = Path(temp.name) / "settings.json"
        override = patch.object(b, "FILE", path)
        override.start()
        self.addCleanup(override.stop)
        self.old = dict(b.DEFAULT, url="http://example.test", password="old",
                        mapping="power=charger0/ActualPower", interval=30)
        del self.old["name"]
        path.write_text(json.dumps(self.old))

    def test_edit_and_delete(self):
        mqtt, sources = b.config()
        second = dict(b.DEFAULT, name="B", interval=12, mapping="x=a.b",
                      subtopic="b", url="https://example.test", action="save")
        result = b.handle(second, mqtt, sources)
        key = result["id"]
        self.assertNotIn("password", result["sources"]["legacy"])
        self.assertTrue(result["sources"]["legacy"]["has_password"])
        self.assertNotIn("mqttpass", result["sources"][key])
        self.assertEqual(b.settings()["legacy"]["password"], "old")
        self.assertEqual(b.settings()[key]["password"], "")
        self.assertEqual(b.settings()[key]["interval"], 12)
        with self.assertRaises(ValueError):
            b.handle(second, *b.config())
        b.handle(dict(action="delete", id=key), *b.config())
        self.assertEqual(list(b.settings()), ["legacy"])

    def test_check_without_mapping_or_publish(self):
        with patch.object(b, "read", return_value={"a": 1}), patch.object(b, "send") as send:
            result = b.handle(dict(action="check", url="http://example.test", mapping="bad"), *b.config())
            self.assertIn("JSON", result["message"])
            self.assertEqual(result["data"], {"a": 1})
            send.assert_not_called()

    def test_password_bound_to_target(self):
        with self.assertRaisesRegex(ValueError, "Ziel"):
            b.handle(dict(action="preview", id="legacy", url="http://other.test"), *b.config())

    def test_shared_broker(self):
        b.save(dict(self.old, prefix="restbridge/fems"))
        mqtt, sources = b.config()
        self.assertEqual(mqtt["base"], "restbridge")
        self.assertEqual(sources["legacy"]["subtopic"], "fems")
        self.assertEqual(b.settings()["legacy"]["prefix"], "restbridge/fems")
        result = b.handle(dict(action="mqtt", local=False, base="home",
                               mqttpass="secret"), mqtt, sources)
        self.assertTrue(result["has_mqttpass"])
        self.assertNotIn("mqttpass", result)
        second = dict(action="save", name="B", mapping="x=a.b", subtopic="test",
                      url="https://example.test", host="ignored")
        key = b.handle(second, *b.config())["id"]
        self.assertEqual(b.settings()[key]["prefix"], "home/test")
        self.assertEqual(b.settings()["legacy"]["prefix"], "home/fems")
        self.assertEqual(b.settings()[key]["mqttpass"], "secret")
        self.assertNotIn("host", b.config()[1][key])
        with self.assertRaises(ValueError):
            b.handle(dict(action="mqtt", host="changed"), *b.config())

    def test_mixed_legacy(self):
        b.save({"sources": {"a": self.old, "b": dict(self.old, host="other", prefix="other")}})
        self.assertEqual(b.settings()["b"]["host"], "other")
        with self.assertRaises(ValueError):
            b.handle(dict(action="mqtt"), *b.config())

    def test_template(self):
        template = json.loads(Path(b.__file__).with_name("templates.json").read_bytes())[0]
        self.assertEqual(len(b.rules(template["mapping"])), 8)
