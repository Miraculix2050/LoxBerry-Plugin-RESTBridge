import base64
import configparser
from html import escape
import signal
import socket
import threading
from functools import lru_cache
from itertools import islice
import uuid
import json
import math
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time
from urllib import request, error, parse

sys.path.insert(0, str(Path(__file__).with_name("vendor") / "python_jsonpath-2.4.1-py3-none-any.whl"))
import jsonpath

ROOT = Path(os.environ.get("RESTBRIDGE_DIR", "."))
FILE = ROOT / "settings.json"
DEFAULT = dict(name="", url="", user="", password="", host="localhost", port=1883,
               mqttuser="", mqttpass="", prefix="restbridge", interval=30,
               mapping="", enabled=False, tls=False, local=True)
MQTT = {k: DEFAULT[k] for k in ("local", "host", "port", "mqttuser", "mqttpass", "tls")}
SOURCE = {k: v for k, v in DEFAULT.items() if k not in MQTT and k != "prefix"}
SOURCE.update(subtopic="", retain=True, initial=True, timed=True, external=False)


def language():
    value = os.environ.get("RESTBRIDGE_LANG", "de").lower()
    return "de" if value.startswith("de") else "en"


@lru_cache(maxsize=2)
def messages(lang):
    local = Path(__file__).resolve().parent.parent / "templates" / "lang"
    if not local.is_dir() and re.fullmatch(r"restbridge[0-9]*", ROOT.name) and len(ROOT.parents) >= 3:
        local = ROOT.parents[2] / "templates" / "plugins" / ROOT.name / "lang"
    directory = Path(os.environ.get("RESTBRIDGE_LANG_DIR", local))
    parser = configparser.ConfigParser(interpolation=None, delimiters=("=",))
    parser.optionxform = str
    parser.read([directory / "language_en.ini", directory / f"language_{lang}.ini"], encoding="utf-8-sig")
    return dict(parser["RESTBRIDGE"])


def tr(key, **params):
    return messages(language())[key].format(**params)


def config():
    if not FILE.exists():
        return dict(MQTT, base="restbridge"), {}
    raw = json.loads(FILE.read_bytes())
    if "mqtt" in raw:
        for source in raw["sources"].values():
            source.setdefault("retain", False)
            source.setdefault("initial", True)
            source.setdefault("timed", True)
            source.setdefault("external", False)
        return raw["mqtt"], raw["sources"]
    if "sources" not in raw:
        name = "FENECON" if "charger0/" in raw["mapping"] else tr("DEFAULT_SOURCE")
        raw = {"sources": {"legacy": dict(raw, name=name)}}
    sources = {}
    brokers = []
    for key, old in raw["sources"].items():
        c = {**DEFAULT, "retain": False, **old}
        connection = {k: c[k] for k in MQTT}
        brokers.append(connection)
        sources[key] = {k: c.get(k, v) for k, v in SOURCE.items()}
        sources[key]["subtopic"] = c["prefix"]
    mqtt = dict(brokers[0] if brokers else MQTT)
    if any(item != mqtt for item in brokers):
        # Keep legacy destinations until the operator explicitly unifies them.
        for c, connection in zip(sources.values(), brokers):
            c["_legacy"] = connection
    shared = all(c["subtopic"].startswith("restbridge/") for c in sources.values())
    mqtt["base"] = "restbridge" if shared else ""
    if shared:
        for c in sources.values():
            c["subtopic"] = c["subtopic"][len("restbridge/"):]
    return mqtt, sources


def runtime(mqtt, c):
    prefix = "/".join(filter(None, (mqtt["base"], c["subtopic"])))
    return {**c, **c.get("_legacy", mqtt), "prefix": prefix}


def settings():
    mqtt, sources = config()
    return {key: runtime(mqtt, c) for key, c in sources.items()}


def display_mapping(c):
    if "/rest/channel/charger" not in c["url"]:
        return c["mapping"]
    return re.sub(r"= (charger[01]/\w+)$",
                  lambda m: "= " + legacy_path([], m.group(1)), c["mapping"], flags=re.M)


def public(sources):
    return {i: {**{k: c[k] for k in SOURCE if k != "password"},
                "mapping": display_mapping(c), "has_password": bool(c["password"])} for i, c in sources.items()}


def public_mqtt(mqtt):
    return {**{k: v for k, v in mqtt.items() if k != "mqttpass"},
            "has_mqttpass": bool(mqtt["mqttpass"])}


def save(c):
    write_json(FILE, c)


def write_json(path, c):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        f.write(json.dumps(c).encode())
    os.replace(f.name, path)


def valid_topic(s):
    return re.fullmatch(r"[\w.-]+(?:/[\w.-]+)*", s)


def validate_url(c):
    try:
        url = parse.urlsplit(c["url"])
        if url.port == 0:
            raise ValueError
    except ValueError:
        raise ValueError(tr("URL_INVALID")) from None
    if url.scheme not in ("http", "https") or not url.hostname or url.username is not None:
        raise ValueError(tr("URL_INVALID"))


def validate(c):
    validate_url(c)
    if not c["name"].strip():
        raise ValueError(tr("NAME_MISSING"))
    if not valid_topic(c["prefix"]) or not c["host"].strip():
        raise ValueError(tr("BROKER_TOPIC"))
    if not any(c.get(k) for k in ("initial", "timed", "external")):
        raise ValueError(tr("NEED_TRIGGER"))
    if not 5 <= c["interval"] <= 86400 or not 1 <= c["port"] <= 65535:
        raise ValueError(tr("INTERVAL_PORT"))
    if RESERVED.intersection(rules(c["mapping"])):
        raise ValueError(tr("RESERVED"))


@lru_cache(maxsize=256)
def expression(path):
    return jsonpath.compile(path, strict=True)


def rules(text):
    result = {}
    for line in text.splitlines():
        if not line.strip():
            continue
        name, sep, path = line.partition("=")
        name = name.strip()
        if not sep or not valid_topic(name) or name in result or not path.strip():
            raise ValueError(tr("BAD_RULE"))
        path = path.strip()
        if path.startswith("$"):
            try:
                expression(path)
            except jsonpath.JSONPathError as exc:
                raise ValueError(tr("BAD_PATH", name=name, exc=exc)) from None
        result[name] = path
    return result


class NoRedirect(request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def finite_number(token):
    number = float(token)
    if not math.isfinite(number):
        raise ValueError(tr("INVALID_JSON"))
    return number


def read(c):
    req = request.Request(c["url"], headers={"Accept": "application/json"})
    if c["user"]:
        token = base64.b64encode((c["user"] + ":" + c["password"]).encode())
        req.add_header("Authorization", "Basic " + token.decode())
    client = request.build_opener(request.ProxyHandler({}), NoRedirect())
    try:
        with client.open(req, timeout=8) as response:
            data = response.read(1048577)
    except error.HTTPError as e:
        raise ValueError("HTTP " + str(e.code)) from e
    if len(data) > 1048576:
        raise ValueError(tr("TOO_BIG"))
    return json.loads(data, parse_float=finite_number, parse_constant=finite_number)


def legacy_path(data, path):
    # Compatibility with the original channel and dotted path syntax.
    if isinstance(data, list) and "/" in path:
        return '$[?@.address == ' + json.dumps(path, ensure_ascii=False) + '].value'
    if isinstance(data, dict) and data.get("address") == path and "value" in data:
        return "$.value"
    return "$" + "".join("[" + (str(int(k)) if k.lstrip("-").isdigit()
                                  else json.dumps(k, ensure_ascii=False)) + "]"
                         for k in path.split("."))


def values(data, mapping):
    out = {}
    for name, path in rules(mapping).items():
        if not path.startswith("$"):
            path = legacy_path(data, path)
        if path == "$":
            item = data
        else:
            if not isinstance(data, (dict, list)):
                raise ValueError(tr("SCALAR"))
            matches = list(islice(expression(path).finditer(data), 2))
            if not matches:
                raise ValueError(tr("NO_MATCH", name=name, path=path))
            if len(matches) > 1:
                raise ValueError(tr("MULTIPLE", name=name))
            item = matches[0].value
        if not isinstance(item, (str, int, float)):
            raise ValueError(tr("NO_SCALAR", name=name))
        out[name] = item
    return out


def broker(c):
    if not c["local"]:
        return c
    script = 'print encode_json(LoxBerry::IO::mqtt_connectiondetails())'
    details = json.loads(subprocess.check_output(
        ["/usr/bin/perl", "-I/opt/loxberry/libs/perllib", "-MLoxBerry::IO",
         "-MJSON::PP", "-e", script], timeout=5))
    if details["brokerhost"] not in ("localhost", "127.0.0.1", "::1") or details.get("tls"):
        raise ValueError(tr("MANUAL"))
    return dict(c, host=details["brokerhost"], port=int(details["brokerport"]),
                mqttuser=details["brokeruser"], mqttpass=details["brokerpass"], tls=False)


LOXONE_EPOCH = 1230768000
HEARTBEAT = 30
RESERVED = {"status", "last_success", "last_success_unix", "response_time"}


def stamps(name, now):
    return {name: int(now) - LOXONE_EPOCH, name + "_unix": int(now)}


def trigger_topic(base, source):
    return (base or ROOT.name) + "/trigger/" + source["subtopic"]


class TriggerInbox:
    def __init__(self):
        self.lock = threading.Lock()
        self.requests = set()
        self.topics = {}

    def on_message(self, client, userdata, msg):
        if msg.retain or msg.payload != b"1":
            return
        with self.lock:
            if msg.topic in self.topics:
                self.requests.add(self.topics[msg.topic])

    def take(self, key):
        with self.lock:
            if key not in self.requests:
                return False
            self.requests.remove(key)
            return True

    def sync(self, client, topics, fresh):
        from paho.mqtt.subscribeoptions import SubscribeOptions
        with self.lock:
            old = self.topics
            self.topics = topics
            self.requests.intersection_update(key for topic, key in topics.items()
                                              if not fresh and old.get(topic) == key)
        for topic in old.keys() - topics.keys():
            if not fresh and client.unsubscribe(topic)[0]:
                raise ConnectionError("MQTT unsubscribe")
        for topic in topics:
            if fresh or topic not in old:
                opts = SubscribeOptions(qos=1, noLocal=True, retainAsPublished=True, retainHandling=2)
                if client.subscribe(topic, options=opts)[0]:
                    raise ConnectionError("MQTT subscribe")


def manual_socket():
    path = ROOT / ".trigger.sock"
    path.unlink(missing_ok=True)
    inbox = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
    inbox.bind(str(path))
    path.chmod(0o600)
    inbox.setblocking(False)
    return inbox


def requested_keys(inbox):
    keys = set()
    for _ in range(64):
        try:
            keys.add(inbox.recv(512).decode("utf8", "replace"))
        except BlockingIOError:
            break
    return keys


def request_now(key):
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as sender:
            sender.settimeout(1)
            sender.sendto(key.encode(), str(ROOT / ".trigger.sock"))
    except OSError:
        raise ValueError(tr("NOT_RUNNING")) from None
    return tr("QUEUED")


class Connection:
    """One MQTT network loop per broker, shared by all of its sources."""
    def __init__(self, mqtt):
        from paho.mqtt import client
        cfg = broker(mqtt)
        self.base = mqtt["base"] or ROOT.name
        self.ready = threading.Event()
        self.connected = threading.Event()
        self.next_beat = 0
        self.inbox = TriggerInbox()
        options = {"protocol": client.MQTTv5} if mqtt.get("_external") else {}
        if hasattr(client, "CallbackAPIVersion"):
            options["callback_api_version"] = client.CallbackAPIVersion.VERSION2
        self.client = client.Client(**options)
        self.client.on_message = self.inbox.on_message
        if cfg["mqttuser"]:
            self.client.username_pw_set(cfg["mqttuser"], cfg["mqttpass"])
        if cfg["tls"]:
            self.client.tls_set()
        self.client.will_set(self.base + "/status", "0", qos=1, retain=True)
        self.client.reconnect_delay_set(min_delay=1, max_delay=30)
        self.client.max_queued_messages_set(512)
        self.client.on_connect = self.on_connect
        self.client.on_disconnect = self.on_disconnect
        self.client.connect_async(cfg["host"], cfg["port"], keepalive=30)
        self.client.loop_start()

    def on_connect(self, client, userdata, flags, reason, *args):
        if reason == 0:
            self.ready.set()
            self.connected.set()

    def on_disconnect(self, *args):
        self.connected.clear()

    def put(self, prefix, key, value, retain=True):
        if not self.connected.is_set():
            raise ConnectionError("MQTT offline")
        payload = value if isinstance(value, str) else json.dumps(value, allow_nan=False)
        msg = self.client.publish(prefix + "/" + key, payload, qos=1, retain=retain)
        if msg.rc:
            raise ConnectionError("MQTT publish")
        return msg

    def heartbeat(self, now):
        for key, value in stamps("heartbeat", time.time()).items():
            self.put(self.base, key, value, retain=False)
        self.next_beat = now + HEARTBEAT

    def close(self, prefixes):
        try:
            if self.connected.is_set():
                for prefix in prefixes:
                    self.put(prefix, "status", 0)
                final = self.put(self.base, "status", 0)
                final.wait_for_publish(timeout=3)
                if not final.is_published():
                    report(tr("UNCONFIRMED"), "WARNING")
        except (ConnectionError, RuntimeError, ValueError):
            report(tr("UNAVAILABLE"), "WARNING")
        finally:
            self.client.disconnect()
            self.client.loop_stop()


class Retained:
    """Track only measurement topics we have published, across restarts."""
    def __init__(self, path):
        self.path = path
        self.entries = json.loads(path.read_bytes()) if path.exists() else {}

    @staticmethod
    def endpoint(mqtt):
        # Base topic and credentials can change without changing the broker.
        return "local" if mqtt["local"] else json.dumps([mqtt["host"].lower(), mqtt["port"]])

    def commit(self, endpoint, topics):
        updated = dict(self.entries)
        if topics:
            updated[endpoint] = topics
        else:
            updated.pop(endpoint, None)
        if updated != self.entries:
            write_json(self.path, updated)
            self.entries = updated

    def remember(self, endpoint, owner, c, result):
        if not c.get("retain") or not result.get("values"):
            return
        topics = dict(self.entries.get(endpoint, {}))
        for name in result["values"]:
            topics[c["prefix"] + "/" + name] = owner
        # Persist before publishing so even a crash cannot orphan the topics.
        self.commit(endpoint, topics)

    def reconcile(self, endpoint, link, sources):
        known = dict(self.entries.get(endpoint, {}))
        if not known:
            return
        # Pausing a source leaves its retained measurements intact.
        wanted = {c["prefix"] + "/" + name: owner
                  for owner, c in sources.items() if c.get("retain")
                  for name in rules(c["mapping"])}
        stale = [topic for topic, owner in known.items() if wanted.get(topic) != owner]
        for offset in range(0, len(stale), 64):
            batch = {topic: link.put(*topic.rsplit("/", 1), "", retain=True)
                     for topic in stale[offset:offset + 64]}
            try:
                list(batch.values())[-1].wait_for_publish(timeout=3)
                confirmed = [topic for topic, msg in batch.items() if msg.is_published()]
            except RuntimeError as exc:
                raise ConnectionError("MQTT cleanup") from exc
            for topic in confirmed:
                del known[topic]
            self.commit(endpoint, dict(known))
            if len(confirmed) != len(batch):
                raise ConnectionError("MQTT cleanup")


def send(link, c, result):
    prefix = c["prefix"]
    if "ms" in result:
        link.put(prefix, "response_time", result["ms"])
    if "values" not in result:
        return link.put(prefix, "status", 0)
    for name, value in result["values"].items():
        link.put(prefix, name, value, retain=c.get("retain", False))
    for key, value in stamps("last_success", result["time"]).items():
        link.put(prefix, key, value)
    return link.put(prefix, "status", 1)


def report(message, level="INFO"):
    import fcntl
    if "REQUEST_METHOD" not in os.environ:
        print(message, flush=True)
    if not re.fullmatch(r"restbridge[0-9]*", ROOT.name):
        return
    directory = ROOT.parents[2] / "log" / "plugins" / ROOT.name
    path = directory / "service.log"
    clean = " ".join(message.splitlines())[:400]
    try:
        directory.mkdir(exist_ok=True)
        with (directory / ".service.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            if path.exists() and path.stat().st_size >= 512 * 1024:
                path.replace(directory / "previous.log")
            with path.open("a", encoding="utf8") as log:
                log.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} <{level}> {clean}\n")
    except OSError as exc:
        print("Logdatei:", type(exc).__name__, file=sys.stderr, flush=True)


def poll(c):
    start = time.monotonic()
    try:
        validate(c)
        data = read(c)
        elapsed = time.monotonic() - start
        return dict(values=values(data, c["mapping"]), ms=round(elapsed * 1000), time=int(time.time()))
    except Exception as exc:
        detail = str(exc) if re.fullmatch(r"HTTP [0-9]{3}", str(exc)) else type(exc).__name__
        return dict(error=detail, ms=round((time.monotonic() - start) * 1000))


def start_job(key):
    # The worker only reads REST. A pipe could block on a large JSON response.
    output = tempfile.TemporaryFile()
    proc = subprocess.Popen([sys.executable, __file__, "poll", key], stdout=output)
    return proc, output, time.monotonic()


def finish_job(job):
    proc, output, start = job
    with output:
        if proc.poll() is None:
            proc.kill()
            proc.wait()
            return dict(error="Timeout", ms=round((time.monotonic() - start) * 1000))
        if not proc.returncode:
            output.seek(0)
            try:
                return json.load(output)
            except ValueError:
                pass
        return dict(error=tr("WORKER_FAILED"))


def connections(mqtt, sources):
    # Older installations may still have per-source broker settings.
    groups = {}
    for key, source in sources.items():
        cfg = {**mqtt, **source.get("_legacy", {})}
        group = tuple(sorted(cfg.items()))
        groups.setdefault(group, {})[key] = runtime(mqtt, source)
    if not groups:
        groups[tuple(sorted(mqtt.items()))] = {}
    return {tuple(sorted((*group, ("_external", any(c["external"] and c["enabled"] for c in items.values()))))): items
            for group, items in groups.items()}


def discard_job(ident, jobs, due, pending):
    if ident in jobs:
        finish_job(jobs.pop(ident))
    due.pop(ident, None)
    pending.pop(ident, None)


class LastPoll:
    """In-memory only. A failed attempt must not erase the last success."""
    def __init__(self):
        self.success_time = None
        self.values = {}
        self.ms = None
        self.ok = False

    def record(self, c, result):
        self.ok = "values" in result
        self.ms = result.get("ms")
        if self.ok:
            self.success_time = result["time"]
            self.values = result["values"] if c["retain"] else {}

    def replay(self, link, c):
        prefix = c["prefix"]
        if self.ms is not None:
            link.put(prefix, "response_time", self.ms)
        if self.success_time is not None:
            if c["retain"]:
                for name, value in self.values.items():
                    link.put(prefix, name, value, retain=True)
            for name, value in stamps("last_success", self.success_time).items():
                link.put(prefix, name, value)
        link.put(prefix, "status", int(self.ok))


def poll_identity(c):
    # Display names, broker credentials and other sources' subscriptions
    # do not change the REST request, its meaning or its schedule.
    return tuple(c[k] for k in ("enabled", "url", "user", "password", "mapping",
                                "prefix", "retain", "initial", "timed", "interval",
                                "external")) + (Retained.endpoint(c),)


def should_start(c, now, due, ident, requested):
    if ident not in due:
        due[ident] = now + c["interval"]
        return c["initial"] or requested
    if c["timed"] and now >= due[ident]:
        due[ident] = now + c["interval"]
        return True
    return requested


def run():
    if "RESTBRIDGE_LANG" not in os.environ:
        try:
            os.environ["RESTBRIDGE_LANG"] = subprocess.check_output(
                ["/usr/bin/perl", "-I/opt/loxberry/libs/perllib", "-MLoxBerry::System",
                 "-e", "print LoxBerry::System::lblanguage()"], text=True, timeout=5).strip()
        except (OSError, subprocess.SubprocessError):
            os.environ["RESTBRIDGE_LANG"] = "de"
    report(tr("STARTED", pid=os.getpid()))
    stopping = threading.Event()
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, lambda *_: stopping.set())
    manual = manual_socket()
    retained = Retained(ROOT / "retained.json")
    links, jobs, due, previous, pending = {}, {}, {}, {}, {}
    cache, identities = {}, {}
    try:
        while not stopping.is_set():
            now = time.monotonic()
            groups = connections(*config())
            commands = requested_keys(manual)
            # Schedule by source ID, independently of MQTT connection lifetime.
            current = {key: c for sources in groups.values() for key, c in sources.items()}
            updated = {key: poll_identity(c) for key, c in current.items() if c["enabled"]}
            for key, identity in identities.items():
                if updated.get(key) != identity:
                    discard_job(key, jobs, due, pending)
                    cache.pop(key, None)
            identities = updated
            for group in list(links):
                if group not in groups:
                    links.pop(group).close(c["prefix"] for key, c in previous[group].items()
                                           if current.get(key, {}).get("prefix") != c["prefix"])
            completed = {}
            for key, (proc, _, start) in list(jobs.items()):
                if proc.poll() is None and now - start < 25:
                    continue
                result = finish_job(jobs.pop(key))
                c = current[key]
                cache.setdefault(key, LastPoll()).record(c, result)
                completed[key] = result
                if "error" in result:
                    report(f'{c["name"]} {tr("FAILED")}: {result["error"]}', "ERROR")
            for group, sources in groups.items():
                old = previous.get(group, {})
                try:
                    if group not in links:
                        links[group] = Connection(dict(group))
                    link = links[group]
                    if not link.connected.is_set():
                        continue
                    fresh = link.ready.is_set()
                    if fresh:
                        link.ready.clear()
                        report(tr("MQTT_CONNECTED"))
                    endpoint = retained.endpoint(dict(group))
                    if fresh or sources != old:
                        if dict(group)["_external"]:
                            topics = {trigger_topic(link.base, c): key for key, c in sources.items()
                                      if c["enabled"] and c["external"]}
                            link.inbox.sync(link.client, topics, fresh)
                        retained.reconcile(endpoint, link, sources)
                    for key, c in old.items():
                        if sources.get(key, {}).get("prefix") != c["prefix"]:
                            link.put(c["prefix"], "status", 0)
                    for key, c in sources.items():
                        if not c["enabled"] and (fresh or c != old.get(key)):
                            link.put(c["prefix"], "status", 0)
                        elif fresh and key in cache:
                            entry = cache[key]
                            if entry.values:
                                retained.remember(endpoint, key, c, {"values": entry.values})
                            entry.replay(link, c)
                    if fresh:
                        link.put(link.base, "status", 1)
                    if fresh or now >= link.next_beat:
                        link.heartbeat(now)
                    for key, c in sources.items():
                        if not c["enabled"]:
                            continue
                        requested = link.inbox.take(key) or key in commands
                        if key in jobs:
                            continue
                        if key in completed:
                            if not fresh:
                                result = completed[key]
                                retained.remember(endpoint, key, c, result)
                                msg = send(link, c, result)
                                if "values" in result:
                                    pending[key] = (msg, c["name"], len(result["values"]))
                            # A trigger arriving during this poll shares its result.
                            requested = False
                        if should_start(c, now, due, key, requested):
                            jobs[key] = start_job(key)
                except (ConnectionError, OSError, ValueError, subprocess.SubprocessError) as exc:
                    report("MQTT: " + type(exc).__name__, "ERROR")
                    if group in links:
                        links[group].ready.set()
            for ident, (msg, name, count) in list(pending.items()):
                if msg.is_published():
                    report(f"{name} MQTT OK: {count}")
                    del pending[ident]

            previous = groups
            stopping.wait(1)
    finally:
        manual.close()
        for job in jobs.values():
            finish_job(job)
        for link in links.values():
            link.close([])


def service(command):
    # The installer uses the same validated plugin folder as the systemd unit.
    if not re.fullmatch(r"restbridge[0-9]*", ROOT.name):
        raise ValueError(tr("UNIT_NAME"))
    unit = ROOT.name + ".service"
    if command not in ("status", "restart", "start", "stop"):
        raise ValueError(tr("UNIT_ACTION"))
    try:
        if command != "status":
            subprocess.run(["/usr/bin/sudo", "-n", "/bin/systemctl", command, unit],
                           check=True, capture_output=True, timeout=15)
            report(tr("SERVICE_ACTION") + " " + command)
        info = subprocess.check_output(
            ["/bin/systemctl", "show", unit, "-p", "LoadState", "-p", "ActiveState",
             "-p", "SubState", "-p", "MainPID"], text=True, timeout=5)
    except subprocess.TimeoutExpired:
        raise ValueError(tr("UNIT_TIMEOUT")) from None
    except (OSError, subprocess.CalledProcessError):
        raise ValueError(tr("UNIT_ERROR")) from None
    props = dict(line.split("=", 1) for line in info.splitlines() if "=" in line)
    if props.get("LoadState") != "loaded":
        raise ValueError(tr("UNIT_MISSING"))
    return dict(state=props["ActiveState"], sub=props["SubState"], pid=int(props["MainPID"]))


def api(payload):
    if payload.get("action") == "service":
        return service(payload.get("command"))
    import fcntl
    with (ROOT / ".settings.lock").open("a") as lock:
        if payload["action"] in ("save", "delete", "mqtt"):
            fcntl.flock(lock, fcntl.LOCK_EX)
        return handle(payload, *config())


def check_topics(mqtt, sources):
    base = mqtt["base"] or ROOT.name
    used = {base + "/" + key for key in ("status", "heartbeat", "heartbeat_unix")}
    for source in sources.values():
        if source.get("external"):
            topic = trigger_topic(base, source)
            if topic in used or len(topic.encode()) > 65535:
                raise ValueError(tr("TOPIC_CONFLICT", topic=topic))
            used.add(topic)
        prefix = runtime(mqtt, source)["prefix"]
        for key in RESERVED | rules(source["mapping"]).keys():
            topic = prefix + "/" + key
            if topic in used or len(topic.encode()) > 65535:
                raise ValueError(tr("TOPIC_CONFLICT", topic=topic))
            used.add(topic)


def handle(payload, mqtt, sources):
    # JSON booleans must not be interpreted as integers or vice versa.
    fields = dict(DEFAULT, initial=True, timed=True, external=False, retain=True, base="", subtopic="", clear_password=False,
                  clear_mqttpass=False, unify=False, id="")
    if any(type(payload[k]) is not type(v) for k, v in fields.items() if k in payload):
        raise ValueError(tr("REJECTED"))
    mixed = any("_legacy" in c for c in sources.values())
    if payload["action"] == "mqtt":
        if mixed and not payload.get("unify"):
            raise ValueError(tr("CONFIRM_ALL"))
        updated = {k: payload.get(k, v) for k, v in mqtt.items() if k != "mqttpass"}
        updated["mqttpass"] = payload.get("mqttpass", "")
        if not updated["mqttpass"] and not payload.get("clear_mqttpass"):
            if mqtt["mqttpass"] and any(updated[k] != mqtt[k] for k in ("host", "port", "tls", "mqttuser")):
                raise ValueError(tr("BROKER_CHANGED"))
            updated["mqttpass"] = mqtt["mqttpass"]
        if updated["base"] and not valid_topic(updated["base"]):
            raise ValueError(tr("BAD_BASE"))
        if not updated["host"].strip() or not 1 <= updated["port"] <= 65535:
            raise ValueError(tr("HOST_PORT"))
        check_topics(updated, sources)
        broker(updated)
        for c in sources.values():
            c.pop("_legacy", None)
        save({"mqtt": updated, "sources": sources})
        return public_mqtt(updated)
    if mixed and payload["action"] == "save":
        raise ValueError(tr("SAVE_FIRST"))
    key = payload.get("id", "")
    if key and key not in sources:
        raise ValueError(tr("REMOVED"))
    if payload["action"] == "now":
        if not key or not sources[key]["enabled"]:
            raise ValueError(tr("NOT_ACTIVE"))
        return request_now(key)
    if payload["action"] == "delete" and key:
        del sources[key]
        save({"mqtt": mqtt, "sources": sources})
        return {"sources": public(sources), "id": next(iter(sources), "")}
    old = sources.get(key, SOURCE)
    c = {k: payload.get(k, v) for k, v in SOURCE.items()}
    for flag in ("retain", "initial", "timed", "external"):
        c[flag] = payload.get(flag, old[flag])
    if not c["password"] and not payload.get("clear_password"):
        if old["password"] and any(c[k] != old[k] for k in ("url", "user")):
            raise ValueError(tr("TARGET_CHANGED"))
        c["password"] = old["password"]
    validate_url(c)
    if payload["action"] == "check":
        data = read(c)
        count = len(data) if isinstance(data, (list, dict)) else 1
        return {"message": tr("CONNECTED", count=count),
                "data": data}
    if payload["action"] == "preview":
        data = read(c)
        return values(data, c["mapping"]) if c["mapping"].strip() else data
    if payload["action"] != "save" or not rules(c["mapping"]):
        raise ValueError(tr("ONE_RULE"))
    if c["enabled"]:
        broker(mqtt)
    if not valid_topic(c["subtopic"]):
        raise ValueError(tr("BAD_SUB"))
    validate(runtime(mqtt, c))
    key = key or uuid.uuid4().hex
    for other, item in sources.items():
        if other != key and item["subtopic"] == c["subtopic"]:
            raise ValueError(tr("DUPLICATE"))
    sources = {**sources, key: c}
    check_topics(mqtt, sources)
    save({"mqtt": mqtt, "sources": sources})
    return {"sources": public(sources), "id": key}


def page():
    if os.environ.get("REQUEST_METHOD") == "POST":
        print("Cache-Control: no-store")
        print("X-Frame-Options: SAMEORIGIN")
        print("Content-Type: application/json; charset=utf-8\n")
        try:
            size = int(os.environ.get("CONTENT_LENGTH", "0"))
            if os.environ.get("HTTP_X_RESTBRIDGE") != "1" or not 0 < size <= 65536:
                raise ValueError(tr("REJECTED"))
            result = api(json.loads(sys.stdin.buffer.read(size)))
            body = json.dumps({"result": result}, allow_nan=False)
        except json.JSONDecodeError:
            body = json.dumps({"error": tr("INVALID_JSON")})
        except (error.URLError, TimeoutError):
            body = json.dumps({"error": tr("UNREACHABLE")})
        except ValueError as e:
            body = json.dumps({"error": str(e)})
        except Exception as e:
            body = json.dumps({"error": tr("REQUEST_ERROR") + " (" + type(e).__name__ + ")"})
        print(body)
    else:
        templates = Path(__file__).with_name("templates.json")
        mqtt, sources = config()
        model = dict(language=language(), folder=ROOT.name, sources=public(sources), defaults=public({"new": SOURCE})["new"],
                     mqtt=public_mqtt(mqtt), mixed=any("_legacy" in c for c in sources.values()),
                     templates=json.loads(templates.read_bytes()))
        html = Path(__file__).with_name("ui.html").read_text(encoding="utf8")
        html = html.replace("__LANG__", language())
        labels = messages(language())
        for template in model["templates"]:
            if "hint_key" in template:
                template["hint"] = labels[template.pop("hint_key")]
        html = re.sub(r"\{\{([A-Z_]+)\}\}", lambda m: escape(labels[m[1]]), html)
        html = re.sub(r"__TEXT_([A-Z_]+)__", lambda m: json.dumps(labels[m[1]]).replace("<", "\\u003c"), html)
        print(html.replace("__CONFIG__", json.dumps(model).replace("<", "\\u003c")))


if __name__ == "__main__":
    if sys.argv[1:] == ["run"]:
        run()
    elif sys.argv[1:2] == ["poll"]:
        source = settings().get(sys.argv[2])
        if source and source["enabled"]:
            print(json.dumps(poll(source), allow_nan=False))
    else:
        sys.stdout.reconfigure(encoding="utf8")
        page()
