import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

import bridge as b


class RetainTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "retained.json"
        self.store = b.Retained(self.path)
        self.source = dict(b.SOURCE, prefix="home/device", mapping="a=$.value")
        self.link = Mock()
        self.link.put.return_value.is_published.return_value = True

    def test_existing_sources_keep_nonretained_default(self):
        self.assertTrue(b.SOURCE["retain"])
        path = self.path.with_name("settings.json")
        with patch.object(b, "FILE", path):
            b.save(b.DEFAULT)
            self.assertFalse(b.config()[1]["legacy"]["retain"])
            old = dict(b.SOURCE)
            del old["retain"]
            b.save(dict(mqtt=dict(b.MQTT, base="home"), sources={"old": old}))
            original = path.read_bytes()
            self.assertFalse(b.public(b.config()[1])["old"]["retain"])
            self.assertEqual(original, path.read_bytes())

    def test_publish_flag_does_not_change_status(self):
        for retain in (True, False):
            b.send(self.link, dict(self.source, retain=retain),
                   {"values": {"a": 0}, "time": 1700000000})
            self.link.put.assert_any_call("home/device", "a", 0, retain=retain)
            self.link.put.assert_called_with("home/device", "status", 1)

    def test_retry_after_unconfirmed_deletion(self):
        self.store.remember("local", "id", self.source, {"values": {"a": 12}})
        self.link.put.return_value.is_published.return_value = False
        with self.assertRaises(ConnectionError):
            self.store.reconcile("local", self.link, {})
        self.link.put.assert_called_once_with("home/device", "a", "", retain=True)
        self.link.put.return_value.is_published.return_value = True
        b.Retained(self.path).reconcile("local", self.link, {})
        self.assertEqual(json.loads(self.path.read_bytes()), {})

    def test_pause_and_other_brokers_leave_readings_alone(self):
        self.store.remember("local", "id", self.source, {"values": {"a": 12}})
        self.store.reconcile("other", self.link, {})
        self.store.reconcile("local", self.link, {"id": dict(self.source, enabled=False)})
        self.link.put.assert_not_called()
        self.store.reconcile("local", self.link, {"id": dict(self.source, retain=False)})
        self.link.put.assert_called_once_with("home/device", "a", "", retain=True)
