"""Exercise MQTT 5 retained filtering, UDP gateway and local poll requests."""
import socket
from live_mqtt import (b, base, client, Handler, ThreadingHTTPServer, threading,
                       tempfile, Path, subprocess, sys, os, time, receive, expect)

reads = []


class Counter(Handler):
    def do_GET(self):
        reads.append(time.monotonic())
        super().do_GET()


def main():
    m = b.broker(b.MQTT)
    observer = client.Client(client.CallbackAPIVersion.VERSION2)
    observer.username_pw_set(m["mqttuser"], m["mqttpass"])
    observer.on_message = receive
    observer.connect(m["host"], m["port"])
    observer.subscribe(base + "/#", qos=1)
    observer.loop_start()
    server = ThreadingHTTPServer(("127.0.0.1", 0), Counter)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    topic = base + "/trigger/errors"

    def publish(payload, retain=False):
        observer.publish(topic, payload, qos=1, retain=retain).wait_for_publish(3)

    with tempfile.TemporaryDirectory() as tmp:
        b.ROOT = Path(tmp)
        b.FILE = b.ROOT / "settings.json"
        source = dict(b.SOURCE, url=f"http://127.0.0.1:{server.server_port}/",
                      interval=12, mapping="power=$.power", enabled=True,
                      initial=False, timed=False, external=True, name="Test", subtopic="errors")
        cfg = dict(mqtt=dict(b.MQTT, base=base), sources={"test": source})
        b.save(cfg)
        publish("1", True)
        proc = subprocess.Popen([sys.executable, b.__file__, "run"], env=dict(os.environ, RESTBRIDGE_DIR=tmp))
        try:
            expect("status", "1")
            publish("0")
            publish("1", True)
            time.sleep(3)
            assert not reads, reads
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as udp:
                for _ in range(5):
                    udp.sendto(f"publish {topic} 1".encode(), ("127.0.0.1", 11884))
            expect("errors/power", "42")
            time.sleep(2)
            assert len(reads) == 1, reads
            b.api(dict(action="now", id="test"))
            expect("errors/power", "42")
            assert len(reads) == 2, reads
            source.update(initial=True, timed=True)
            b.save(cfg)
            expect("errors/power", "42")
            time.sleep(3)
            publish("1")
            expect("errors/power", "42")
            expect("errors/power", "42")
            assert len(reads) == 5 and 10 <= reads[4] - reads[2] <= 14, reads
            source.update(enabled=False)
            b.save(cfg)
            expect("errors/status", "0")
            publish("1")
            time.sleep(3)
            assert len(reads) == 5, reads
            print("PASS retained replay, live retain, UDP burst, manual, schedule, disabled")
        finally:
            proc.terminate()
            proc.wait(timeout=10)
            publish("", True)
            for key in ["status", "errors/power", "errors/status", "errors/last_success",
                        "errors/last_success_unix", "errors/response_time"]:
                observer.publish(base+"/"+key, b"", qos=1, retain=True).wait_for_publish(3)
            observer.disconnect()
            observer.loop_stop()
            server.shutdown()


if __name__ == "__main__":
    main()
