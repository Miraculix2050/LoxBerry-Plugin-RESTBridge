# REST Bridge for LoxBerry

[Deutsch](../de/README.md) · [Project](../../README.md)

You need LoxBerry 4, an MQTT broker and an HTTP(S) endpoint that returns JSON on GET. Install the plugin ZIP through the LoxBerry plugin manager. REST Bridge can use LoxBerry's credentials for the local broker. Save the MQTT settings once for all sources.

## Keep two sensors apart when their order changes

Suppose a weather station returns this response. The outdoor sensor might come second on the next request.

```json
{"sensors":[{"id":"outdoor","temp":7.5},{"id":"indoor","temp":21}]}
```

Use **Check configuration** to verify both IDs appear in your response. Set the base topic to `restbridge`, the source subtopic to `weather` and use these two mapping rules.

```text
outdoor_c = $.sensors[?@.id == "outdoor"].temp
indoor_c = $.sensors[?@.id == "indoor"].temp
```

The preview should show **7.5** outdoors and **21** indoors. Subscribe to `restbridge/weather/#`, enable the source and save it. Expect `7.5` on `restbridge/weather/outdoor_c` at the next poll.

**Why filter by ID?** `$.sensors[0].temp` always selects the first sensor. Automatic suggestions infer unique keys from the current response. Check whether the suggested ID remains stable after the device restarts.

Each rule must return exactly one number, string or boolean. If the indoor sensor disappears, the outdoor value is also skipped for that poll. Put optional readings in a separate source with a different subtopic if they can disappear independently. This adds another REST request.

## Poll FENECON faults hourly and on demand

Create a separate source with subtopic `fems-fehler` for faults so power readings can keep their shorter interval. Use **Check configuration** to identify the fault channels your system exposes. The copy icon on the right of the JSON response header copies the entire formatted response even when collapsed. Check for sensitive data before sharing it.

Enable **Scheduled polling** at **3600 seconds** and **External MQTT trigger**. Enable and save the source. If a scheduled poll runs at 10:00 and an extra request arrives at 10:23, the next scheduled poll still runs at 11:00.

- For FEMS diagnostics on state changes, select **Poll once on startup and activation** and **External MQTT trigger**. Disable scheduled polling. This gives Loxone current values even if no state changes after a restart.
- For strictly on-demand requests, enable only the external trigger. For a single request without repeats, enable only the startup option.
- **Poll now** uses the saved active source and publishes readings to MQTT even when external triggering is off. Preview does not publish.

### What changes in 0.12.0?

Startup polling defaults to on for **existing sources** too. If a GET request causes an action or must only run on demand, disable the source before upgrading. Turn off startup polling before enabling it again.

The first poll runs when MQTT connects. Enabling a source or changing its URL, source credentials, mapping, destination topic, Retain setting or triggers also reinitializes it. Renaming it alone has no effect. The first poll starts the regular interval. With startup polling off, the timer waits one full interval. A failed request waits for the next scheduled or explicit trigger.

**Reconnecting to MQTT does not itself trigger a REST request.** The schedule continues. An overdue poll runs after reconnection. REST Bridge republishes the last source status, response time and available success timestamps. Only sources with Retain enabled also replay their last successful readings. A later failure remains visible as status `0`. Replayed readings keep the original success time.

The cache lives in memory. On restart the service reports its own connection status. It publishes a new status for an active source only after a poll. Until then the broker may still supply a previous status. Check `last_success` too. A source without a successful poll has no new success timestamp.

### Virtual output in Loxone Config

This example uses the LoxBerry MQTT gateway and the same broker as REST Bridge. Substitute the **LoxBerry IP address** and verify the UDP input port configured on the gateway.

| Setting | Example |
| --- | --- |
| Virtual output address | `/dev/udp/192.168.1.10/11884` |
| Virtual output command name | Refresh FENECON faults |
| Command for ON | `publish restbridge/trigger/fems-fehler 1` |
| Command for OFF | Leave empty |

Connect the command to a short pulse. Watch `restbridge/fems-fehler/last_success` and `restbridge/fems-fehler/status`. A successful request advances the timestamp and sets status to `1`. UDP itself does not acknowledge delivery.

The copy icon copies the topic only. REST Bridge generates `<base topic>/trigger/<subtopic>`, using the plugin folder name when the base is empty. Renaming a source preserves its topic. Update the Loxone command if the base topic or subtopic changes.

External triggering requires an MQTT 5 capable broker and permission to subscribe to the trigger topic. Send exactly `1` without Retain. Retained messages and other values are ignored. Simultaneous triggers are combined. Requests for the same source never run in parallel. Commands received while the source is disabled or MQTT is disconnected are not replayed.

## When should I use Retain?

Under **MQTT mapping**, **Store the last reading for each topic on the broker (Retain)** applies to all readings from the source. It is on for new sources. Existing sources continue without Retain after upgrading until you enable it.

- **State** such as temperature or battery level is available immediately to new subscribers after the first successful retained publication. Check status and age in Loxone before using it.
- **Events** such as a doorbell press should have Retain off to avoid replaying an old event on restart. Use a second source with its own subtopic if necessary.

Pausing a source preserves its readings and sets its status to `0`. Turning off Retain, removing or renaming a reading, changing the source subtopic or base topic, or deleting a source clears the affected retained readings. Subscribers receive an empty MQTT message for each deletion. Treat it as **deleted**, not a numeric zero. Status and heartbeat keep their own rules.

Cleanup resumes after a disconnect when the service reconnects. Give each source its own topics. Before switching brokers, disable Retain on the old broker and verify with a fresh subscription that no stored readings arrive.

## FENECON with a single PV input

The template queries two PV inputs through the read-only FEMS REST interface on port 8084. Replace `fems.local` with the actual hostname and enter the REST password. Check which addresses FEMS returns. If only `charger0` is available, remove all `pv2/` rules. For power alone, use this single rule.

```text
pv1/leistung_w = $[?@.address == "charger0/ActualPower"].value
```

With the default topics the result appears on `restbridge/fems/pv1/leistung_w`. Check the units reported by your device. Divide mV, mA or Wh by 1000 in Loxone to obtain V, A or kWh. Renaming a topic does not convert the value.

## When can Loxone use a reading?

Check both the service and the source. After a disconnect, the broker may still report the last successful source status.

| Topic | What to check |
| --- | --- |
| `restbridge/status` | `1` means connected. A clean stop or the MQTT Last Will sets it to `0`. |
| `restbridge/heartbeat` | Sent every 30 seconds. Reset a 90-second timer on each message. Treat readings as stale if it expires. |
| `restbridge/fems/status` | Only `1` indicates that the last request and mapping succeeded. |
| `restbridge/fems/last_success` | Compare the age with the polling interval. For a 60-second interval, a possible threshold is 150 seconds. |
| `restbridge/fems/response_time` | REST request duration in milliseconds. |

The broker retains status, last success and response time. After Loxone restarts, wait for a fresh measurement. Track failures separately so that missing power data cannot be mistaken for 0 W.

`heartbeat` and `last_success` use Loxone time in seconds since 1 January 2009 UTC. Other systems can use `heartbeat_unix` and `last_success_unix`. With an empty base topic, service topics start with the plugin folder name.

## Troubleshooting missing readings

- **Nothing on `restbridge/#`** – Check the base topic, broker and subscriber permissions. Polling pauses while the broker is disconnected.
- **Heartbeat present, source status 0** – Check that the source is enabled, verify credentials and inspect the preview. Use the final URL directly. Redirects are blocked and responses are limited to 1 MiB.
- **Correct preview, unexpected topic** – Check the base topic, source subtopic and the name before the equals sign. Renaming a source preserves its saved subtopic.
- **Intermittent failures** – Compare response time with the polling interval (5 to 86,400 seconds). Requests for the same source never overlap. Check `service.log` and its previous copy `previous.log` in the LoxBerry log manager.

Use HTTPS where possible and a read-only account. Enter credentials in the dedicated fields. Protect configuration backups because manually entered passwords are stored in plain text.

## Upgrading from an earlier version

Back up the configuration before upgrading. Skip version 0.9.2 because its installer deletes the settings. Upgrades to 0.9.3 or later preserve saved settings. For a single source from version 0.1.0, REST Bridge writes the new format on the first save or deletion. Restore the backup if you return to 0.1.0.

If your sources use different brokers, check that all subscribers can access their topics on the shared broker before confirming the switch. Existing destinations remain in use until you confirm.
