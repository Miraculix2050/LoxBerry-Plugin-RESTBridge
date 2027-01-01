import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch, Mock, call
import bridge as b


class StartupTests(unittest.TestCase):
    def test_existing_config_defaults_without_rewrite(self):
        old = dict(b.SOURCE, timed=False, external=True)
        del old["initial"]
        with tempfile.TemporaryDirectory() as tmp, patch.object(b, "FILE", Path(tmp) / "settings.json"):
            b.save(dict(mqtt=dict(b.MQTT, base="home"), sources={"diag": old}))
            original = b.FILE.read_bytes()
            self.assertTrue(b.settings()["diag"]["initial"])
            self.assertEqual(original, b.FILE.read_bytes())

    def test_initial_only_and_simultaneous_trigger(self):
        due = {}
        cfg = dict(b.SOURCE, timed=False, external=False, name="Test",
                   url="http://example.test", subtopic="s", mapping="value=$")
        b.validate(b.runtime(dict(b.MQTT, base="home"), cfg))
        self.assertTrue(b.should_start(cfg, 10, due, "s", True))
        self.assertFalse(b.should_start(cfg, 1000, due, "s", False))

    def test_delayed_first_poll_and_deadline(self):
        due = {}
        cfg = dict(b.SOURCE, initial=False, interval=60)
        self.assertFalse(b.should_start(cfg, 10, due, "s", False))
        self.assertTrue(b.should_start(cfg, 40, due, "s", True))
        self.assertTrue(b.should_start(cfg, 70, due, "s", False))
        self.assertFalse(b.should_start(cfg, 80, due, "s", False))
        self.assertTrue(b.should_start(cfg, 155, due, "s", False))

    def test_display_name_and_other_subscriptions(self):
        cfg = b.runtime(dict(b.MQTT, base="home"), dict(b.SOURCE, subtopic="s"))
        self.assertEqual(b.poll_identity(cfg), b.poll_identity(dict(cfg, name="New", _external=True)))
        self.assertNotEqual(b.poll_identity(cfg), b.poll_identity(dict(cfg, mapping="new=$")))

    def test_last_attempt_does_not_replace_success(self):
        for retain in (True, False):
            cfg = dict(prefix="home/s", retain=retain)
            entry = b.LastPoll()
            entry.record(cfg, dict(values={"watts": 0}, ms=8, time=b.LOXONE_EPOCH + 100))
            entry.record(cfg, dict(error="HTTP 503", ms=45))
            link = Mock()
            entry.replay(link, cfg)
            expected = [call("home/s", "response_time", 45)]
            if retain:
                expected.append(call("home/s", "watts", 0, retain=True))
            expected.extend([call("home/s", "last_success", 100),
                             call("home/s", "last_success_unix", b.LOXONE_EPOCH + 100),
                             call("home/s", "status", 0)])
            self.assertEqual(link.put.call_args_list, expected)

    def test_no_success_to_replay(self):
        link = Mock()
        cfg = dict(prefix="home/s", retain=True)
        entry = b.LastPoll()
        entry.record(cfg, dict(error="Timeout", ms=25000))
        entry.replay(link, cfg)
        self.assertEqual(link.put.call_args_list, [call("home/s", "response_time", 25000),
                                                  call("home/s", "status", 0)])
