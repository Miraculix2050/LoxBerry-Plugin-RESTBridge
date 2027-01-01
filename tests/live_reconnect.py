"""Isolated MQTT disconnects on a test broker. No broker restart required."""
from collections import Counter
import signal
from live_mqtt import (b, base, client, Handler, ThreadingHTTPServer, threading,
                       tempfile, Path, subprocess, sys, os, time)

calls = Counter()
fail = set(["broken"])


class CounterHandler(Handler):
    def do_GET(self):
        key = self.path.lstrip("/")
        calls[key] += 1
        if key in fail:
            self.send_error(503)
            return
        super().do_GET()


# The signal closes only the test service's MQTT transport.
probe = """
import bridge as b, signal, socket
links = []
class Probe(b.Connection):
    def __init__(self, cfg):
        super().__init__(cfg)
        links.append(self)
b.Connection = Probe
signal.signal(signal.SIGUSR1, lambda *_: links[-1].client.socket().shutdown(socket.SHUT_RDWR))
b.run()
"""


def main():
    m = b.broker(b.MQTT)
    observer = client.Client(client.CallbackAPIVersion.VERSION2)
    observer.username_pw_set(m["mqttuser"], m["mqttpass"])
    received = []
    observer.on_message = lambda _, __, msg: received.append((msg.topic[len(base)+1:], msg.payload.decode()))
    observer.connect(m["host"], m["port"])
    observer.subscribe(base + "/#", qos=1)
    observer.loop_start()
    server = ThreadingHTTPServer(("127.0.0.1", 0), CounterHandler)
    threading.Thread(target=server.serve_forever, daemon=True).start()

    def wait(key, value, start=0):
        for _ in range(160):
            if (key, value) in received[start:]:
                return
            time.sleep(.1)
        raise AssertionError((key, value, received[start:], calls))

    with tempfile.TemporaryDirectory() as tmp:
        sources = {key: dict(b.SOURCE, url=f"http://127.0.0.1:{server.server_port}/{key}",
                             name=key, subtopic=key, enabled=key != "off", timed=key == "timer",
                             external=key != "timer", interval=3600, mapping="power=$.power",
                             initial=key != "idle", retain=key != "timer")
                   for key in ("timer", "diag", "broken", "idle", "off")}
        def save():
            b.write_json(Path(tmp, "settings.json"), dict(mqtt=dict(b.MQTT, base=base), sources=sources))
        save()
        proc = subprocess.Popen([sys.executable, "-c", probe], env=dict(os.environ, RESTBRIDGE_DIR=tmp))
        try:
            wait("status", "1")
            observer.publish(base+"/trigger/diag", "1")
            wait("timer/status", "1")
            wait("diag/status", "1")
            wait("broken/status", "0")
            assert ("diag/status", "0") not in received
            expected = Counter(timer=1, diag=1, broken=1)
            assert calls == expected, calls
            original = dict(received)
            for empty in (False, True):
                if empty:
                    fail.add("diag")
                    start = len(received)
                    observer.publish(base+"/trigger/diag", "1")
                    wait("diag/status", "0", start)
                    expected["diag"] += 1
                    original["diag/response_time"] = dict(received)["diag/response_time"]
                    for key in ("diag", "timer", "broken"):
                        for name in (*b.RESERVED, "power"):
                            observer.publish(base+"/"+key+"/"+name, b"", qos=1, retain=True).wait_for_publish(3)
                start = len(received)
                proc.send_signal(signal.SIGUSR1)
                wait("status", "1", start)
                time.sleep(2)
                replay = dict(received[start:])
                assert calls == expected, calls
                assert replay["diag/power"] == "42" and "timer/power" not in replay
                assert replay["diag/status"] == ("0" if empty else "1")
                assert replay["broken/status"] == "0" and "broken/last_success" not in replay
                assert "idle/status" not in replay and "idle/power" not in replay
                for key in ("timer", "diag"):
                    for name in ("last_success", "last_success_unix", "response_time"):
                        topic = key + "/" + name
                        assert original[topic] == replay[topic], topic
            sources["off"]["enabled"] = True
            start = len(received)
            save()
            wait("off/status", "1", start)
            expected["off"] = 1
            sources["off"]["mapping"] = "changed=$.power"
            save()
            wait("off/changed", "42")
            expected["off"] += 1
            assert calls == expected, calls
            print("PASS initial, trigger race, reconnect, failure, timestamps, activation, mapping", calls)
        finally:
            proc.terminate()
            proc.wait(timeout=12)
            for key in set(k for k, _ in received):
                observer.publish(base+"/"+key, b"", qos=1, retain=True).wait_for_publish(3)
            observer.disconnect()
            observer.loop_stop()
            server.shutdown()


if __name__ == "__main__":
    main()
