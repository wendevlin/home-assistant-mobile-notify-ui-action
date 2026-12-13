# Mobile Notify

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

**Bild einfrieren:** Ohne diese Option schickt HA nur `/api/camera_proxy/...` – das Handy lädt das Bild erst beim Empfang, also evtl. ein paar Sekunden zu spät. Mit der Option (Standard: an) wird das Bild sofort gespeichert und per signierter URL verschickt (Dateien werden nach 2 Tagen gelöscht, Ordner `config/.mobile_notify_snapshots`).

### `mobile_notify.clear` – Benachrichtigung entfernen

Handys + Tag → schickt `clear_notification`.

## Installation

**HACS:** Repository als benutzerdefiniertes Repository (Typ *Integration*) hinzufügen, installieren, HA neu starten.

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

## Hinweise

- Ein Handy erscheint nur, wenn in der Companion App Benachrichtigungen aktiv sind (sonst gibt es `notify.mobile_app_<name>` nicht – die Aktion meldet das mit einer klaren Fehlermeldung).
- Android-only-Felder werden an iPhones nicht mitgeschickt und umgekehrt.
- Getestet mit Home Assistant 2026.2.
