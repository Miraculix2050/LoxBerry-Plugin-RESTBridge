import unittest
from unittest.mock import patch
import bridge as b


class Review(unittest.TestCase):
    def setUp(self):
        self.mqtt = dict(b.MQTT, base="home", local=False)
        self.sensor = dict(b.SOURCE, url="http://sensor.test", name="A",
                           subtopic="room", mapping="temp=$.value")

    def test_nested_topics(self):
        for topic in ("temp", "status", "last_success"):
            parent = dict(self.sensor, mapping=f"sub/{topic}=$.value")
            child = dict(self.sensor, subtopic="room/sub")
            with self.assertRaisesRegex(ValueError, "home/room/sub/" + topic):
                b.check_topics(self.mqtt, {"a": parent, "b": child})
        b.check_topics(self.mqtt, {"a": self.sensor, "b": child})

    def test_empty_base_cannot_shadow_service(self):
        with patch.object(b, "ROOT", b.Path("/tmp/restbridge")), patch.object(b, "save") as save:
            with self.assertRaisesRegex(ValueError, "restbridge/status"):
                b.handle(dict(action="mqtt", base=""), self.mqtt,
                         {"a": dict(self.sensor, subtopic="restbridge")})
            save.assert_not_called()

    def test_invalid_config_never_saved(self):
        with patch.object(b, "save") as save:
            for field, value in (("local", "false"), ("port", True), ("mqttpass", [])):
                with self.assertRaises(ValueError):
                    b.handle({"action": "mqtt", field: value}, self.mqtt, {})
            for url in ("http://sensor:0", "http://sensor:bad", "http://sensor:99999"):
                with self.assertRaises(ValueError):
                    b.validate_url({"url": url})
            save.assert_not_called()

    def test_nonfinite_json(self):
        with patch.object(b.request, "build_opener") as opener:
            response = opener.return_value.open.return_value.__enter__.return_value
            for number in (b"NaN", b"-Infinity", b"1e500"):
                response.read.return_value = b'{"value":' + number + b'}'
                with self.assertRaises(ValueError):
                    b.read(self.sensor)

    def test_config_change_discards_previous_poll(self):
        jobs, due, pending = {1: "old"}, {1: 20}, {1: "old"}
        with patch.object(b, "finish_job") as finish:
            b.discard_job(1, jobs, due, pending)
            finish.assert_called_once_with("old")
        self.assertFalse(jobs or due or pending)
