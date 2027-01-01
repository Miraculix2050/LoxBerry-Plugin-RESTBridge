# REST Bridge für LoxBerry

[English](../en/README.md) · [Projekt](../../README.md)

Du brauchst LoxBerry 4, einen erreichbaren MQTT-Broker und eine HTTP(S)-Adresse, die bei einem GET-Aufruf JSON liefert. Installiere das Plugin-ZIP über die LoxBerry-Pluginverwaltung. Für den lokalen Broker übernimmt REST Bridge die LoxBerry-Zugangsdaten. Speichere die MQTT-Einstellungen einmal für alle Quellen.

## Zwei Sensoren sicher auseinanderhalten

Angenommen, eine Wetterstation liefert diese Antwort. Beim nächsten Abruf kann der Außensensor an zweiter Stelle stehen.

```json
{"sensors":[{"id":"outdoor","temp":7.5},{"id":"indoor","temp":21}]}
```

Prüfe mit **Konfiguration prüfen**, ob beide Kennungen in deiner Antwort vorkommen. Verwende als Basis-Topic `restbridge`, als Untertopic `wetter` und als Mapping diese beiden Zeilen.

```text
aussen_c = $.sensors[?@.id == "outdoor"].temp
innen_c = $.sensors[?@.id == "indoor"].temp
```

Die Vorschau sollte außen **7,5** und innen **21** ergeben. Abonniere `restbridge/wetter/#`, aktiviere die Quelle und speichere sie. Beim nächsten Abruf solltest du auf `restbridge/wetter/aussen_c` den Wert `7.5` sehen.

**Warum ein Filter?** `$.sensors[0].temp` liefert immer den ersten Sensor. Die Automatik erkennt eindeutige Schlüssel nur anhand der aktuellen Antwort. Prüfe, ob die vorgeschlagene Kennung auch nach einem Neustart des Geräts gleich bleibt.

Jede Zeile muss genau eine Zahl, einen Text oder einen Wahrheitswert liefern. Fehlt etwa der Innensensor, entfällt auch der Außenwert für diesen Durchlauf. Lege für gelegentlich fehlende Werte eine separate Quelle mit eigenem Untertopic an. Das verursacht eine zusätzliche REST-Abfrage.

## FENECON-Fehler stündlich und bei Bedarf abfragen

Verwende für die Fehlerabfrage eine eigene Quelle mit dem Untertopic `fems-fehler`. So kannst du die Leistung weiterhin häufiger abfragen. Prüfe mit **Konfiguration prüfen**, welche Fehlerkanäle deine Anlage liefert. Das Kopiersymbol rechts neben **JSON-Antwort anzeigen** kopiert die vollständige formatierte Antwort auch bei eingeklapptem Abschnitt. Prüfe den Inhalt auf vertrauliche Daten, bevor du ihn weitergibst.

Aktiviere **Zeitgesteuerte Abfrage** mit **3600 Sekunden** und **Externer Trigger über MQTT**. Aktiviere die Quelle und speichere sie. Bei einer Abfrage um 10:00 Uhr und einem zusätzlichen Trigger um 10:23 Uhr bleibt die nächste planmäßige Abfrage bei 11:00 Uhr.

- Für FEMS-Diagnosen bei Zustandsänderungen wähle **Beim Start und Aktivieren einmalig abfragen** und **Externer Trigger über MQTT**. Lass die Zeitsteuerung aus. Nach einem Neustart erhält Loxone so auch ohne Zustandsänderung aktuelle Werte.
- Für reine Abfragen auf Anforderung lasse nur den externen Trigger eingeschaltet. Für eine einmalige Abfrage ohne Wiederholung genügt die Initialabfrage allein.
- **Jetzt abfragen** verwendet die gespeicherte aktive Quelle und sendet die Messwerte über MQTT. Das funktioniert auch ohne externen Trigger. Die Vorschau sendet nichts.

### Was ändert sich ab 0.12.0?

Die Initialabfrage ist auch für **bestehende Quellen** standardmäßig eingeschaltet. Wenn ein GET-Aufruf eine Aktion auslöst oder nur auf Anforderung erfolgen soll, deaktiviere die Quelle vor dem Update und schalte danach die Initialabfrage vor dem Aktivieren aus.

Der erste Abruf erfolgt, sobald MQTT verbunden ist. Auch das Aktivieren und Änderungen an Adresse, Zugangsdaten der Quelle, Mapping, Ziel-Topic, Retain oder Auslösern starten die Quelle neu. Eine reine Umbenennung hat keine Auswirkung. Bei aktiver Zeitsteuerung beginnt das Intervall mit dem ersten Abruf. Ohne Initialabfrage wartet der Timer zunächst ein volles Intervall. Ein Fehler führt ohne weiteren Auslöser zu keinem erneuten Versuch.

**Ein MQTT-Verbindungsabbruch löst keine zusätzliche REST-Abfrage aus.** Der Zeitplan läuft weiter. Ein inzwischen fälliger Abruf erfolgt nach der Wiederverbindung. REST Bridge sendet den letzten Quellenstatus, die Antwortzeit und vorhandene Erfolgszeitstempel erneut. Nur bei aktiviertem Retain sendet es auch die letzten erfolgreichen Messwerte erneut. Ein späterer Fehler bleibt als Status `0` sichtbar. Die alten Messwerte behalten ihren ursprünglichen Erfolgszeitpunkt.

Der Zwischenspeicher liegt im Arbeitsspeicher. Beim Neustart meldet der Dienst seinen eigenen Verbindungszustand. Für aktive Quellen sendet er erst nach dem Abruf einen neuen Status. Der Broker kann bis dahin noch den alten Status liefern. Prüfe deshalb auch `last_success`. Ohne erfolgreichen Abruf wird kein Erfolgszeitpunkt erfunden.

### Virtueller Ausgang in Loxone Config

Dieses Beispiel nutzt das LoxBerry-MQTT-Gateway und denselben Broker wie REST Bridge. Ersetze die Beispiel-IP durch die **IP des LoxBerry** und prüfe den UDP-Eingangsport des Gateways.

| Einstellung | Beispiel |
| --- | --- |
| Virtueller Ausgang – Adresse | `/dev/udp/192.168.1.10/11884` |
| Virtueller Ausgang Befehl – Bezeichnung | FENECON-Fehler aktualisieren |
| Befehl bei EIN | `publish restbridge/trigger/fems-fehler 1` |
| Befehl bei AUS | leer lassen |

Verbinde den Befehl mit einem kurzen Impuls. Beobachte `restbridge/fems-fehler/last_success` und `restbridge/fems-fehler/status`. Bei Erfolg steigt der Zeitstempel und der Status ist `1`. UDP selbst bestätigt die Zustellung nicht. [Loxone erklärt die Einrichtung eines virtuellen UDP-Ausgangs](https://www.loxone.com/dede/kb/kommunikation-mit-udp/).

Das Kopiersymbol beim Auslöser kopiert nur das Topic. REST Bridge bildet es aus `<Basis-Topic>/trigger/<Untertopic>`. Bei leerer Basis verwendet es den Plugin-Ordnernamen. Der Anzeigename darf sich ändern. Nach einer Änderung des Basis- oder Untertopics musst du den Loxone-Befehl anpassen.

Der externe Trigger benötigt einen MQTT-5-fähigen Broker und Leserechte für das Trigger-Topic. Sende genau `1` ohne Retain. Gespeicherte Nachrichten und andere Werte werden ignoriert. Mehrere gleichzeitig eintreffende Trigger werden zusammengefasst. Während einer laufenden Abfrage startet keine zweite. Bei inaktiver Quelle oder fehlender MQTT-Verbindung werden Befehle nicht nachgeholt.

## Wann ist Retain sinnvoll?

Im **MQTT-Mapping** gilt **Letzten Messwert pro Topic im Broker speichern (Retain)** für alle Messwerte einer Quelle. Bei neuen Quellen ist es eingeschaltet. Bestehende Quellen senden nach dem Update weiterhin ohne Retain, bis du es aktivierst.

- **Zustände** wie Temperatur oder Ladezustand sind mit Retain beim Abonnieren sofort verfügbar, sobald die Quelle einmal erfolgreich gesendet hat. Prüfe in Loxone zusätzlich Status und Alter des Werts.
- **Ereignisse** wie ein Klingelsignal sollten ohne Retain gesendet werden, damit ein Neustart kein altes Ereignis erneut auslöst. Verwende bei Bedarf eine zweite Quelle mit eigenem Untertopic.

Beim Pausieren bleiben die letzten Werte erhalten, der Quellenstatus wird `0`. Wenn du Retain ausschaltest, Messwerte entfernst oder umbenennst, ein Untertopic oder das Basis-Topic änderst oder eine Quelle löschst, räumt REST Bridge die betroffenen alten Messwert-Topics auf. Aktive Abonnenten empfangen dabei eine leere MQTT-Nachricht. Diese bedeutet **gelöscht**, nicht den Messwert null. Status und Heartbeat behalten ihre eigenen Regeln.

Bei einer Unterbrechung wird die Bereinigung nach dem Wiederverbinden nachgeholt. Verwende für jede Quelle eigene Topics. Vor einem Brokerwechsel schalte Retain am bisherigen Broker aus und prüfe mit einem neuen Abonnement, dass keine alten Messwerte mehr eintreffen.

## FENECON mit nur einem PV-Eingang

Die Vorlage fragt über die lesende FEMS-REST-Schnittstelle auf Port 8084 zwei PV-Eingänge ab. Ersetze `fems.local` durch den erreichbaren Hostnamen und trage das REST-Passwort ein. Prüfe, welche Adressen FEMS tatsächlich zurückgibt. Falls nur `charger0` vorhanden ist, entferne alle Zeilen mit `pv2/`. Für die Leistung allein genügt diese Zeile.

```text
pv1/leistung_w = $[?@.address == "charger0/ActualPower"].value
```

Das Ergebnis liegt bei den Standard-Topics auf `restbridge/fems/pv1/leistung_w`. Prüfe die Einheiten deiner Anlage. Für V, A oder kWh teile Werte aus mV, mA oder Wh in Loxone durch 1000. Der Topic-Name allein rechnet nichts um.

## Wann darf Loxone einen Wert verwenden?

Prüfe Dienst und Quelle gemeinsam. Nach einem Verbindungsabbruch kann der Broker für die Quelle noch den letzten erfolgreichen Status liefern.

| Topic | Prüfung |
| --- | --- |
| `restbridge/status` | `1` bedeutet verbunden. Beim Stoppen oder per MQTT Last Will wird `0` gesendet. |
| `restbridge/heartbeat` | Alle 30 Sekunden neu. Starte bei jeder Nachricht einen 90-Sekunden-Timer neu. Bei Ablauf sind die Daten veraltet. |
| `restbridge/fems/status` | Nur bei `1` war der letzte Abruf samt Mapping erfolgreich. |
| `restbridge/fems/last_success` | Vergleiche das Alter mit dem Abfrageintervall. Bei 60 Sekunden Intervall sind 150 Sekunden ein möglicher Grenzwert. |
| `restbridge/fems/response_time` | Dauer der REST-Abfrage in Millisekunden. |

Status, letzter Erfolg und Antwortzeit bleiben beim Broker gespeichert. Warte nach einem Neustart von Loxone auf einen neuen Messwert. Verwende bei Ausfall einen eigenen Fehlerzustand, damit etwa ein fehlender Leistungswert nicht als 0 W gilt.

`heartbeat` und `last_success` zählen UTC-Sekunden seit dem 1. Januar 2009 für Loxone. Andere Systeme können `heartbeat_unix` und `last_success_unix` verwenden. Bei leerem Basis-Topic beginnen die Dienst-Topics mit dem Plugin-Ordnernamen.

## Wenn Werte fehlen

- **Keine Nachrichten unter `restbridge/#`** – Prüfe Basis-Topic, Broker und Leserechte des Abonnenten. Ohne Broker-Verbindung pausieren die REST-Abfragen.
- **Heartbeat vorhanden, Quellenstatus 0** – Prüfe Aktivierung, Zugangsdaten und Vorschau. Verwende direkt die Ziel-URL. Weiterleitungen werden abgelehnt, Antworten sind auf 1 MiB begrenzt.
- **Vorschau korrekt, falsches Topic** – Vergleiche Basis-Topic, Untertopic und den Namen links vom Gleichheitszeichen. Eine umbenannte Quelle behält ihr gespeichertes Untertopic.
- **Sporadische Fehler** – Vergleiche die Antwortzeit mit dem Intervall (5 bis 86 400 Sekunden). Laufende Abrufe derselben Quelle überlappen sich nicht. Details stehen im LoxBerry-Log-Manager in `service.log` und in der Vorgängerdatei `previous.log`.

Verwende möglichst HTTPS und ein Konto mit Leserechten. Zugangsdaten gehören in die dafür vorgesehenen Felder. Schütze Sicherungen der Konfiguration, da manuell eingegebene Passwörter unverschlüsselt gespeichert werden.

## Wechsel von einer älteren Version

Sichere vor dem Update die Konfiguration. Überspringe Version 0.9.2, da deren Installer die Einstellungen löscht. Ab 0.9.3 übernimmt das Update die gespeicherten Einstellungen. Bei einer Einzelquelle aus Version 0.1.0 schreibt REST Bridge beim ersten Speichern oder Löschen das neue Format. Für eine Rückkehr zu 0.1.0 benötigst du die Sicherung.

Falls Quellen bisher unterschiedliche Broker verwenden, prüfe vor dem Bestätigen des gemeinsamen Brokers, ob alle Empfänger dort ihre Topics abonnieren können. Bis zur Bestätigung bleiben die bisherigen Ziele erhalten.
