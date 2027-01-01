from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import bridge as b


class TriggerTests(unittest.TestCase):
    def test_schedule(self):
        due = {}
        cfg = dict(b.SOURCE, interval=3600)
        self.assertTrue(b.should_start(cfg, 0, due, "id", False))
        self.assertTrue(b.should_start(cfg, 1380, due, "id", True))
        self.assertFalse(b.should_start(cfg, 3599, due, "id", False))
        self.assertTrue(b.should_start(cfg, 3600, due, "id", True))
        self.assertEqual(due["id"], 7200)
        cfg.update(timed=False, external=True)
        self.assertFalse(b.should_start(cfg, 8000, due, "id", False))
        self.assertTrue(b.should_start(cfg, 8000, due, "id", True))

    def test_invalid_modes_and_topic_collisions(self):
        mqtt = dict(b.MQTT, base="restbridge")
        source = dict(b.SOURCE, name="Test", subtopic="errors", mapping="power=$",
                      url="http://example.test", initial=False, timed=False)
        with self.assertRaises(ValueError):
            b.validate(b.runtime(mqtt, source))
        source["external"] = True
        b.validate(b.runtime(mqtt, source))
        self.assertEqual(b.trigger_topic(mqtt["base"], source), "restbridge/trigger/errors")
        other = dict(source, external=False, timed=True, subtopic="trigger", mapping="errors=$")
        with self.assertRaises(ValueError):
            b.check_topics(mqtt, {"test": source, "other": other})

    def test_subscription_and_replay(self):
        inbox = b.TriggerInbox()
        client = Mock()
        client.subscribe.return_value = client.unsubscribe.return_value = (0, 1)
        topic = "restbridge/trigger/errors"
        inbox.sync(client, {topic: "test"}, True)
        options = client.subscribe.call_args.kwargs["options"]
        self.assertTrue(options.retainAsPublished)
        self.assertEqual(options.retainHandling, 2)
        for retain, value in [(True, b"1"), (False, b"0"), (False, b"true")]:
            inbox.on_message(None, None, SimpleNamespace(topic=topic, retain=retain, payload=value))
            self.assertFalse(inbox.take("test"))
        for _ in range(5):
            inbox.on_message(None, None, SimpleNamespace(topic=topic, retain=False, payload=b"1"))
        self.assertTrue(inbox.take("test"))
        self.assertFalse(inbox.take("test"))
        inbox.sync(client, {}, False)
        client.unsubscribe.assert_called_once_with(topic)

    @patch("bridge.request_now")
    def test_manual_uses_active_saved_source(self, request):
        source = dict(b.SOURCE)
        payload = dict(action="now", id="test", enabled=True)
        with self.assertRaises(ValueError):
            b.handle(payload, {}, {"test": source})
        request.assert_not_called()
        source["enabled"] = True
        b.handle(payload, {}, {"test": source})
        request.assert_called_once_with("test")
