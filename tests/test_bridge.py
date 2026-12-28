import socket
import threading
import unittest
import bridge as b


class Tests(unittest.TestCase):
    def test_channels(self):
        rows = [dict(address="charger1/ActualPower", value=180),
                dict(address="charger0/ActualPower", value=0)]
        self.assertEqual(b.values(rows, "a=charger0/ActualPower\nb=charger1/ActualPower"),
                         {"a": 0, "b": 180})

    def test_generic(self):
        self.assertEqual(b.values({"a": [{"b": -2}]}, "sensor/temp=a.0.b"), {"sensor/temp": -2})

    def test_jsonpath(self):
        data = {"sensor.list": [{"id": "out", "a": 0}, {"id": "in", "a": 8}]}
        mapping = """indoor = $["sensor.list"][?@.id == "in"].a
first = $["sensor.list"][0].a"""
        self.assertEqual(b.values(data, mapping), {"indoor": 8, "first": 0})
        self.assertEqual(b.values(False, "status=$"), {"status": False})
        self.assertEqual(b.values({"nested": {"a": 1}}, "x=$..a"), {"x": 1})
        for path in ('$.missing', '$["sensor.list"][*].a', '$[', '$'):
            with self.assertRaises(ValueError):
                b.values(data, 'x=' + path)

    def test_fems_template(self):
        import json
        from pathlib import Path
        mapping = json.loads(Path(b.__file__).with_name("templates.json").read_bytes())[0]["mapping"]
        data = [{"address": "charger%d/%s" % (i, k), "value": i * 10 + n}
                for i in [1, 0] for n, k in enumerate(["Voltage", "Current", "ActualEnergy", "ActualPower"])]
        result = b.values(data, mapping)
        self.assertEqual(len(result), 8)
        self.assertEqual(result["pv1/leistung_w"], 3)
        self.assertEqual(result["pv2/leistung_w"], 13)

    def test_invalid(self):
        for text in ("bad", "#=a", "x=a\nx=b", "x=unknown", "x=a"):
            with self.assertRaises(ValueError):
                b.values({"a": None}, text)

    def test_mqtt(self):
        # Minimal MQTT 3.1.1 receiver for short QoS 1 messages.
        received = {}
        def broker():
            with server.accept()[0] as s:
                s.settimeout(4)
                with s.makefile("rb") as f:
                    def packet():
                        cmd, size = f.read(2)
                        return cmd, f.read(size)
                    command, connect = packet()
                    self.assertEqual(command, 16)
                    self.assertEqual(connect[7] & 0x3c, 0x2c)
                    self.assertIn(b"restbridge/status", connect)
                    s.sendall(b"\x20\x02\x00\x00")
                    for _ in range(7):
                        cmd, data = packet()
                        self.assertEqual(cmd & 0xfe, 0x32)
                        end = 2 + int.from_bytes(data[:2], "big")
                        received[data[2:end].decode()] = data[end+2:].decode()
                        s.sendall(b"\x40\x02" + data[end:end+2])
        with socket.socket() as server:
            server.bind(("127.0.0.1", 0))
            server.listen()
            worker = threading.Thread(target=broker, daemon=True)
            worker.start()
            link = b.Connection(dict(b.MQTT, base="restbridge", local=False,
                                     host="127.0.0.1", port=server.getsockname()[1]))
            try:
                self.assertTrue(link.connected.wait(4))
                msg = b.send(link, dict(prefix="restbridge/pv"), dict(
                    values={"pv1/w":0, "pv2/w":250}, time=1230768010, ms=12))
                msg.wait_for_publish(4)
                self.assertTrue(msg.is_published())
            finally:
                link.close([])
            worker.join(5)
            self.assertEqual(received, {"restbridge/pv/pv1/w": "0", "restbridge/pv/pv2/w": "250",
                                        "restbridge/pv/status":"1","restbridge/status":"0",
                                        "restbridge/pv/response_time":"12",
                                        "restbridge/pv/last_success":"10",
                                        "restbridge/pv/last_success_unix":"1230768010"})
