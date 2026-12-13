# Mobile Notify

> Test-Projekt: Custom Integration für Home Assistant.

Eine Aktion für Handy-Benachrichtigungen über die Home Assistant Companion App – **komplett mit UI-Selektoren statt YAML-`data:`**.

Im Hintergrund ruft sie einfach die vorhandenen `notify.mobile_app_*`-Aktionen auf und baut das passende `data:` pro Handy (Android oder iOS) zusammen.

## Aktionen

### `mobile_notify.send` – Benachrichtigung an Handys senden

| Bereich | Felder |
|---|---|
| Basis | **Handys** (ein oder mehrere Companion-App-Geräte), Titel, Nachricht |
| Bild / Video | Bild von Kamera- oder Bild-Entität, *Bild einfrieren* (Schnappschuss im Moment des Sendens), iOS Live-Ansicht, Bild/Video aus der Medienbibliothek, Bild-URL, Video-URL |
| Priorität & Verhalten | Priorität (Niedrig / Normal / Hoch / Kritisch), TTL, Tag, Gruppe, Beim Antippen öffnen, Ausblenden nach, Buttons |
| Nur Android | Kanal, Bleibt nach Antippen, Dauerhaft, Nur einmal alarmieren, Android Auto, Sperrbildschirm, Farbe, Statusleisten-Icon, großes Icon, Vibrationsmuster |
| Nur iOS | Untertitel, Ton, App-Badge, Lautstärke kritisch |
| Experte | Zusätzliche rohe `data:` (überschreibt alles andere) |

**Was die Priorität macht:**

| Priorität | Android | iOS |
|---|---|---|
| Niedrig | – | `interruption-level: passive` |
| Normal | – | `interruption-level: active` |
| Hoch | `priority: high`, `ttl: 0` | `interruption-level: time-sensitive` |
| Kritisch | wie Hoch + `channel: alarm_stream` (umgeht „Nicht stören“) | kritischer Hinweis mit Ton (`critical: 1`) |

Ein explizit gesetztes **TTL** überschreibt das automatische `ttl: 0`.

**Bild einfrieren:** Ohne diese Option schickt HA nur `/api/camera_proxy/...` – das Handy lädt das Bild erst beim Empfang, also evtl. ein paar Sekunden zu spät. Mit der Option (Standard: an) wird das Bild sofort in `config/.mobile_notify_snapshots/` gespeichert und per signierter URL verschickt. Die Dateien werden nach 2 Tagen gelöscht (stündliche Prüfung). Klappt das Einfrieren nicht (z. B. Kamera offline), geht die Nachricht trotzdem raus – mit dem Live-Bild und einer Warnung im Log.

### `mobile_notify.clear` – Benachrichtigung entfernen

Handys + Tag → schickt `clear_notification`.

## Installation

**HACS:** *HACS → ⋮ → Benutzerdefinierte Repositories* → `https://github.com/wendevlin/home-assistant-mobile-notify-ui-action`, Typ *Integration* → installieren → HA neu starten.

**Manuell:** Ordner `custom_components/mobile_notify` nach `config/custom_components/` kopieren, HA neu starten.

Danach: *Einstellungen → Geräte & Dienste → Integration hinzufügen → Mobile Notify*.

## Beispiel (so sieht es in YAML aus, wenn man es im UI zusammenklickt)

```yaml
action: mobile_notify.send
data:
  devices:
    - 8f1c0e...   # Geräte-ID(s) aus dem Gerätewähler
  title: Haustür
  message: Es hat geklingelt
  image_entity: camera.haustuer
  snapshot: true
  priority: high
  tag: tuerklingel
  url: /lovelace/kameras
  actions:
    - action: TUER_OEFFNEN
      title: Tür öffnen
```

In YAML/Templates darf man statt Geräte-IDs auch die Notify-Namen angeben, z. B. `devices: [notify.mobile_app_pixel_8]`.

Auf Button-Klicks reagierst du wie gewohnt mit einem Trigger auf das Event `mobile_app_notification_action`.

## Anwendungsfälle

- **Türklingel:** Bild der Türkamera eingefroren, Priorität *Hoch*, Button „Tür öffnen“.
- **Alarmanlage / Wassermelder:** Priorität *Kritisch* – kommt auch bei „Nicht stören“ durch.
- **Waschmaschine fertig:** Priorität *Niedrig*, Tag `waschmaschine`; beim Ausräumen mit `mobile_notify.clear` wieder entfernen.
- **Bewegung im Garten:** Video aus der Medienbibliothek (z. B. Aufnahme von Frigate) anhängen.

### Beispiel: Alarm, kritisch, an zwei Handys

```yaml
action: mobile_notify.send
data:
  devices: [8f1c0e..., 2b7d11...]
  title: Wasseralarm
  message: Wasser im Keller erkannt!
  priority: critical
  tag: wasseralarm
  persistent: true
```

### Beispiel: Benachrichtigung wieder entfernen

```yaml
action: mobile_notify.clear
data:
  devices: [8f1c0e...]
  tag: wasseralarm
```

## Unterstützte Geräte

Alle Geräte mit der offiziellen **Home Assistant Companion App** (Android, iPhone/iPad, Mac), bei denen Benachrichtigungen aktiviert sind. Andere Notify-Dienste (Telegram, E-Mail, …) werden nicht unterstützt.

## Bekannte Einschränkungen

- Die Felder bilden die Companion-App-Funktionen ab, die man am häufigsten braucht. Alles andere (z. B. TTS-Nachrichten, `command_*`, `push.category`) geht über *Experte → Zusätzliche Daten*.
- **Kritisch** auf dem iPhone braucht die Freigabe für kritische Hinweise in der App. Auf Android nutzt *Kritisch* den Kanal `alarm_stream` – ein eigener Kanal im Feld *Kanal* hat Vorrang.
- Android-Einstellungen wie Ton oder Wichtigkeit hängen am **Kanal** und werden nur beim ersten Benutzen eines Kanals übernommen (Verhalten der Android-App).
- Signierte Bild-Links sind 2 Tage gültig. Das Handy lädt das Bild beim Empfang – ist es länger als 2 Tage offline, fehlt das Bild.
- Wird ein Handy in der Companion App umbenannt, ändert sich `notify.mobile_app_<name>`. Mit Geräte-Auswahl im UI passiert nichts, YAML mit Dienst-Namen muss angepasst werden.

## Fehlerbehebung

| Meldung | Lösung |
|---|---|
| „Aktion notify.mobile_app_… existiert nicht“ | In der Companion App Benachrichtigungen erlauben, App einmal öffnen, ggf. HA neu starten. |
| „… ist kein Companion-App-Gerät“ | Im Gerätewähler nur Handys mit der Companion App wählen. |
| „Senden fehlgeschlagen: …“ | Meist das Tageslimit für Push-Nachrichten oder keine Verbindung zum Push-Dienst – Details stehen in der Meldung. Die anderen Handys bekommen die Nachricht trotzdem. |
| Bild fehlt | Log auf „Snapshot of … failed“ prüfen. Bei *Bild-URL* muss das Handy die Adresse erreichen können. |

Debug-Log (zeigt das genaue `data:` pro Handy):

```yaml
logger:
  logs:
    custom_components.mobile_notify: debug
```

## Entfernen

1. *Einstellungen → Geräte & Dienste → Mobile Notify → ⋮ → Löschen*.
2. Über HACS deinstallieren bzw. den Ordner `config/custom_components/mobile_notify` löschen und HA neu starten.
3. Optional den Ordner `config/.mobile_notify_snapshots` löschen.

Automationen, die `mobile_notify.send` benutzen, müssen vorher angepasst werden.

## Hinweise

- Ein Handy erscheint nur, wenn in der Companion App Benachrichtigungen aktiv sind (sonst gibt es `notify.mobile_app_<name>` nicht – die Aktion meldet das mit einer klaren Fehlermeldung).
- Android-only-Felder werden an iPhones nicht mitgeschickt und umgekehrt.
- Getestet mit Home Assistant 2026.2 (hassfest, `mypy --strict`, 21 Tests, 99 % Coverage).
