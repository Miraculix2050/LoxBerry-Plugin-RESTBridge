"""Isolated integration test on a LoxBerry with its local test broker."""
import json
import os
import queue
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from paho.mqtt import client
import bridge as b

base = "restbridge-test/" + uuid.uuid4().hex[:12]
events = queue.Queue()
offline = threading.Event()


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if offline.is_set():
            self.send_error(503)
            return
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b'{"power":42}')


def receive(client, userdata, msg):
    events.put((msg.topic[len(base)+1:], msg.payload.decode(), msg.retain))


def expect(key, value=None, timeout=16, retained=None):
    until = time.monotonic() + timeout
    while True:
        k, v, r = events.get(timeout=max(0.01, until-time.monotonic()))
        print(k, v, r, flush=True)
        if k == key and (value is None or value == v) and (retained is None or retained == r):
            return int(v)
        if time.monotonic() >= until:
            raise TimeoutError(key)


def main():
    m = b.broker(b.MQTT)
    observer = client.Client(client.CallbackAPIVersion.VERSION2)
    observer.username_pw_set(m["mqttuser"], m["mqttpass"])
    observer.on_message = receive
    ready = threading.Event()
    observer.on_subscribe = lambda *_: ready.set()
    observer.connect(m["host"], m["port"])
    observer.subscribe(base + "/#", qos=1)
    observer.loop_start()
    assert ready.wait(5)
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    with tempfile.TemporaryDirectory() as tmp:
        cfg = dict(mqtt=dict(b.MQTT, base=base), sources={"test":dict(
            b.SOURCE, url=f"http://127.0.0.1:{server.server_port}/",
            interval=5, mapping="power = $.power", enabled=True, name="Test", subtopic="sensor")})
        Path(tmp, "settings.json").write_text(json.dumps(cfg))
        def launch():
            return subprocess.Popen([sys.executable,b.__file__,"run"],
                                    env=dict(os.environ,RESTBRIDGE_DIR=tmp))
        proc = launch()
        try:
            expect("status","1")
            beat = expect("heartbeat")
            assert expect("heartbeat_unix") - beat == 1230768000
            expect("sensor/power","42")
            success = expect("sensor/last_success")
            assert expect("sensor/last_success_unix") - success == 1230768000
            expect("sensor/status","1")
            offline.set()
            expect("sensor/status","0")
            observer.subscribe(base+"/sensor/last_success")
            expect("sensor/last_success",str(success),retained=True)
            offline.clear()
            expect("sensor/status","1")
            assert expect("heartbeat",timeout=35) > beat
            proc.kill()
            proc.wait()
            expect("status","0")
            observer.subscribe(base+"/status")
            expect("status","0",retained=True)
            proc = launch()
            expect("status","1")
            expect("sensor/status","1")
            proc.terminate()
            proc.wait(timeout=10)
            expect("sensor/status","0")
            expect("status","0")
            print("PASS LWT, retained, recovery, heartbeat, timestamps, shutdown")
        finally:
            if proc.poll() is None:
                proc.terminate()
                proc.wait(timeout=10)
            for key in ["status","sensor/status","sensor/last_success",
                        "sensor/last_success_unix","sensor/response_time"]:
                observer.publish(base+"/"+key,b"",qos=1,retain=True).wait_for_publish(3)
            observer.disconnect()
            observer.loop_stop()
            server.shutdown()


if __name__ == "__main__":
    main()
