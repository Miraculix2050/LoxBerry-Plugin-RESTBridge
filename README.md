# REST Bridge 0.8.1

REST Bridge liest mehrere unabhängige HTTP(S)-Quellen per GET und veröffentlicht ausgewählte JSON-Werte auf einzelnen MQTT-Topics. Voraussetzung ist LoxBerry 4 mit Python 3 und python3-paho-mqtt (über dpkg/apt angefordert).

## Dienststeuerung

Oben stehen Dienstzustand und Hauptprozess-ID. Bei sichtbarer Seite wird der Status alle 15 Sekunden aktualisiert. OK bedeutet, dass systemd den Prozess als laufend meldet. Der Log-Button öffnet das Dienstprotokoll im LoxBerry-Logbetrachter. Im Log-Manager ist die Datei unter den klassischen Logdateien des Plugins zu finden. Ab 512 KiB wird service.log vor dem nächsten Eintrag als previous.log archiviert. Das systemd-Journal bleibt verfügbar.

Stoppen pausiert alle Quellen bis zum nächsten Start des Dienstes oder Systemneustart. Die gespeicherten Einstellungen und der Autostart bleiben erhalten. Neustart kann laufende Abfragen unterbrechen.

## Oberfläche

Jede gespeicherte Quelle hat einen eigenen, zunächst geschlossenen Abschnitt. Der Browser merkt sich pro Tab die geöffneten Quellen. Neue Quellen öffnen sich sofort. Die Vorlagenauswahl neben **+ Datenquelle** legt einen neuen Entwurf an. Ungespeicherte Eingaben gehen beim Neuladen verloren.

**Konfiguration prüfen** zeigt die JSON-Antwort und verfügbare Pfade. Mit **+ Übernehmen** eine Zuordnung ergänzen, das vorgeschlagene MQTT-Untertopic bei Bedarf anpassen und speichern. Acht Sternchen im leeren Passwortfeld kennzeichnen ein gespeichertes Passwort.

**REST-Datenquelle** und **MQTT-Mapping** lassen sich unabhängig mit Plus und Minus öffnen und schließen. Nach der Konfigurationsprüfung steuert die JSONPath-Adressierung die Vorschläge. Gespeicherte Ausdrücke bleiben unverändert.

- **Automatisch** bevorzugt eindeutige Kennungen wie id, address oder serialNumber und verwendet sonst den Array-Index.
- **Array-Index** nutzt überall die Position in der Liste.
- **Eindeutiger Schlüssel** bietet Felder mit eindeutigen Werten in der aktuellen Antwort an. Einen dauerhaft stabilen Schlüssel wählen. Bei Listen ohne passenden Schlüssel verwendet REST Bridge den Index und zeigt einen Hinweis.

## MQTT für alle Quellen

Der Abschnitt **MQTT · alle Datenquellen** verwaltet Broker und Basis-Topic zentral. Änderungen dort mit **MQTT speichern** bestätigen. Für neue Quellen wird der Name als editierbares Untertopic vorgeschlagen. Nach dem Speichern bleibt es bei Umbenennungen stabil. Ein leeres Basis-Topic ist möglich.

Bestehende Topics bleiben erhalten. Bei unterschiedlichen alten Brokern laufen die Quellen mit ihren bisherigen Zielen weiter, bis der Wechsel zu einem gemeinsamen Broker ausdrücklich bestätigt wurde.

## MQTT-Überwachung

REST Bridge hält je Broker eine Verbindung mit 30 Sekunden Keepalive und automatischer Wiederverbindung offen. Alle Nachrichten verwenden QoS 1. Mit Basis-Topic `restbridge` und Untertopic `fems` ergeben sich folgende Adressen.

| Topic | Bedeutung | Retain |
|---|---|---|
| `restbridge/status` | 1 verbunden, 0 beim Stoppen oder durch den Last Will des Brokers | ja |
| `restbridge/heartbeat` | Loxone-Zeit beim Verbindungsaufbau und alle 30 Sekunden | nein |
| `restbridge/heartbeat_unix` | Derselbe Zeitpunkt als Unix-Zeit | nein |
| `restbridge/fems/status` | 1 letzte Abfrage und Zuordnung erfolgreich, 0 bei Fehler, deaktivierter Quelle oder ausstehender erster Abfrage | ja |
| `restbridge/fems/last_success` | Zeitpunkt der letzten erfolgreichen Abfrage als Loxone-Zeit | ja |
| `restbridge/fems/last_success_unix` | Derselbe Zeitpunkt als Unix-Zeit | ja |
| `restbridge/fems/response_time` | Dauer der REST-Abfrage in Millisekunden | ja |

Loxone-Zeit zählt UTC-Sekunden seit 01.01.2009, Unix-Zeit seit 01.01.1970. Die Differenz beträgt 1 230 768 000 Sekunden. Die vier Namen der Quellenüberwachung sind direkt unter der Quelle reserviert. Bei leerem Basis-Topic verwenden die drei Dienst-Topics den Plugin-Ordnernamen.

Ein Last Will gilt nur für den Dienst. Bei einem Absturz kann ein gespeicherter Quellenstatus noch 1 sein. Deshalb in Loxone zusätzlich Dienststatus und Heartbeat prüfen. Bei 90 Sekunden ohne neuen Heartbeat die Daten als veraltet werten. Das erfasst auch einen Ausfall des Brokers. Ein Fehler der Quelle aktualisiert last_success nicht. Solange der Broker offline ist, pausieren Abfragen. Nach Wiederverbindung werden aktive Quellen sofort neu abgefragt.

## Einrichten

1. ZIP aus dist in der Pluginverwaltung installieren und REST Bridge öffnen.
2. Mit **+ Datenquelle** einen neuen Eintrag anlegen. Name, URL und optional Basic Auth eingeben. **Konfiguration prüfen** testet den Abruf und die JSON-Antwort unabhängig von der Zuordnung. Die Vorschau zeigt bei leerer Zuordnung die JSON-Antwort.
3. Im Bereich **MQTT-Mapping** das Untertopic festlegen und pro Zeile ein Messwert-Topic und einen JSONPath eintragen.
4. Vorschau prüfen. Standardmäßig nutzt das Plugin den lokalen LoxBerry-Broker auf Loopback ohne TLS. Für andere Broker die Automatik abwählen und Host, Port, Zugangsdaten und ggf. TLS eintragen.
5. Je Quelle Untertopic und Intervall wählen, oben in der Quelle **Datenquelle aktivieren** markieren und speichern. Auf dem Broker mit `restbridge/#` prüfen. Messwerte werden ohne Retain gesendet.

## JSONPath

Links vom ersten Gleichheitszeichen steht das relative MQTT-Topic, rechts der Ausdruck für den Wert in der REST-Antwort. Die Wurzel ist `$`. Listen beginnen bei Index 0.

```text
temperatur = $.messungen[0].temp
feuchte = $["Wetter außen"]["relative Feuchte"]
leistung = $.geraete[?@.id == "wechselrichter"].power
pv1/leistung_w = $[?@.address == "charger0/ActualPower"].value
```

Die Beispiele beziehen sich auf verschiedene Geräte. Die Pfadvorschläge verwenden bei Listen nach Möglichkeit einen eindeutigen Schlüssel wie id, address, key oder name. Bei wechselnder Reihenfolge sind Filter zuverlässiger als feste Indizes. Jeder Ausdruck muss genau eine Zahl, einen Text oder einen Wahrheitswert liefern. Fehlende, mehrdeutige oder nicht skalare Ergebnisse verhindern den Versand für diese Quelle im aktuellen Durchlauf. Vor dem Aktivieren die Vorschau prüfen.

REST Bridge verwendet python-jsonpath 2.4.1 im strikten Modus. Das unveränderte Python-Wheel einschließlich MIT-Lizenz ist in `bin/vendor` enthalten. Frühere Punktpfade und FEMS-Zuordnungen werden weiterhin gelesen.

## FENECON

Vorlage laden, fems.local durch die tatsächliche Adresse ersetzen und REST-Passwort eintragen. Das gemeinsame Basis-Topic ist standardmäßig `restbridge`, die Vorlage verwendet `fems` als Untertopic. pv1 steht für charger0, pv2 für charger1. Die Untertopics heißen leistung_w, spannung_mv, strom_ma und energie_wh. Beispiel: `restbridge/fems/pv1/leistung_w`.

## Vorlagen und Upgrade

Die Auswahl einer Vorlage öffnet eine neue, pausierte Quelle. Weitere Vorlagen als Objekte im Array in `bin/templates.json` ergänzen. Felder sind name, url, user, subtopic, interval (Sekunden), mapping (eine Zuordnung pro Zeile) und hint. Keine Passwörter eintragen. Danach das ZIP neu bauen.

Die Einzelkonfiguration aus 0.1.0 bleibt beim Lesen unverändert. Beim ersten Speichern oder Löschen wird das Mehrquellenformat geschrieben. Vor einem Downgrade die ursprüngliche settings.json wiederherstellen.

## Betrieb

Der systemd-Dienst restbridge.service prüft jede Sekunde die Fälligkeit. Neue Quellen starten pausiert. Das Intervall wird vom Start der letzten Abfrage an gerechnet. Bei fehlenden oder ungültigen Werten wird der ganze Durchlauf verworfen. Jede aktive Quelle hat einen eigenen Zeitplan. Laufende Abfragen werden nicht überlappt und nach 25 Sekunden abgebrochen. Protokoll mit `journalctl -u restbridge.service -n 30` prüfen. Antworten sind auf 1 MiB begrenzt, Weiterleitungen deaktiviert. HTTP Basic nur in vertrauenswürdigen Netzen einsetzen. Manuell eingegebene Passwörter liegen unverschlüsselt in settings.json mit eingeschränkten Dateirechten. Keine Geheimnisse in URLs eintragen.

## Entwicklung

Mit Python 3 und paho-mqtt im Python-Suchpfad unter PowerShell testen:

```powershell
$env:PYTHONPATH="bin"
python -m unittest discover -s tests
node --test tests/test_paths.cjs
python build.py
```
Das ZIP enthält ausschließlich die in build.py aufgeführten Installationsdateien.
