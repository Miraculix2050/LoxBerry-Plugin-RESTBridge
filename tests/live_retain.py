"""Exercise the actual service with a unique namespace on the test broker."""
from live_mqtt import (b, base, client, Handler, ThreadingHTTPServer, threading,
                       tempfile, Path, subprocess, sys, os, time, events, receive, expect)


def main():
    m = b.broker(b.MQTT)
    observer = client.Client(client.CallbackAPIVersion.VERSION2)
    observer.username_pw_set(m["mqttuser"], m["mqttpass"])
    ready = threading.Event()
    observer.on_subscribe = lambda *_: ready.set()
    observer.on_message = receive
    observer.connect(m["host"], m["port"])
    observer.loop_start()
    observer.subscribe(base + "/#", qos=1)
    assert ready.wait(5)
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    seen = set()

    def snapshot():
        # A new subscriber receives only the broker's retained values.
        data = {}
        probe = client.Client(client.CallbackAPIVersion.VERSION2)
        probe.username_pw_set(m["mqttuser"], m["mqttpass"])
        probe.on_message = lambda _, __, msg: data.update({msg.topic[len(base)+1:]: msg.payload}) if msg.retain else None
        probe.connect(m["host"], m["port"])
        probe.subscribe(base + "/#", qos=1)
        probe.loop_start()
        time.sleep(1)
        probe.disconnect()
        probe.loop_stop()
        seen.update(data)
        assert data, "No retained status received"
        return {key for key, value in data.items() if value == b"42" and not key.endswith("response_time")}

    with tempfile.TemporaryDirectory() as tmp:
        source = dict(b.SOURCE, url=f"http://127.0.0.1:{server.server_port}/",
                      interval=60, mapping="a=$.power\nb=$.power", enabled=True,
                      name="Test", subtopic="sensor")
        cfg = dict(mqtt=dict(b.MQTT, base=base), sources={"test": source})
        def save():
            b.write_json(Path(tmp, "settings.json"), cfg)
        def launch():
            return subprocess.Popen([sys.executable, b.__file__, "run"],
                                    env=dict(os.environ, RESTBRIDGE_DIR=tmp))
        save()
        proc = launch()
        try:
            expect("sensor/a", "42")
            assert snapshot() == {"sensor/a", "sensor/b"}
            source.update(enabled=False)
            save()
            expect("sensor/status", "0")
            assert snapshot() == {"sensor/a", "sensor/b"}
            source.update(enabled=True, mapping="a=$.power\nnested/c=$.power")
            save()
            expect("sensor/nested/c", "42")
            assert snapshot() == {"sensor/a", "sensor/nested/c"}
            source.update(subtopic="new")
            save()
            expect("new/a", "42")
            assert snapshot() == {"new/a", "new/nested/c"}
            cfg["mqtt"]["base"] = base + "/next"
            save()
            expect("next/new/a", "42")
            assert snapshot() == {"next/new/a", "next/new/nested/c"}
            source.update(retain=False)
            save()
            expect("next/new/a", "42")
            assert not snapshot()
            source.update(retain=True)
            save()
            expect("next/new/a", "42")
            assert snapshot() == {"next/new/a", "next/new/nested/c"}
            proc.terminate()
            proc.wait(timeout=10)
            cfg["sources"].clear()
            save()
            proc = launch()
            expect("next/status", "1")
            assert not snapshot()
            print("PASS retained readings, pause, rename, base, disable and offline deletion")
        finally:
            proc.terminate()
            proc.wait(timeout=10)
            for key in seen:
                observer.publish(base+"/"+key, b"", qos=1, retain=True).wait_for_publish(3)
            observer.disconnect()
            observer.loop_stop()
            server.shutdown()


if __name__ == "__main__":
    main()
