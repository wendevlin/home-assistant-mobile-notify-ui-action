# Mobile Notify – Documentation

- [How it works](#how-it-works)
- [Action: Send notification to phones](#action-send-notification-to-phones-mobile_notifysend)
- [Action: Clear notification](#action-clear-notification-mobile_notifyclear)
- [Priority](#priority)
- [Freeze picture](#freeze-picture)
- [Send text first](#send-text-first)
- [Examples](#examples)
- [Supported devices](#supported-devices)
- [Known limitations](#known-limitations)
- [Troubleshooting](#troubleshooting)
- [Removal](#removal)

## How it works

Mobile Notify adds two actions. When you run one, it looks up the `notify.mobile_app_<name>` action of every phone you picked, builds the matching `data:` for that phone's app (Android or iOS) and calls it. Android-only fields are not sent to iPhones, and vice versa.

The UI is available in English and German.

## Action: Send notification to phones (`mobile_notify.send`)

The fields are grouped into sections. Everything except *Phones* and *Message* is optional.

### Basics

| Field | YAML key | Sent as | Description |
|---|---|---|---|
| Phones | `devices` | – | One or more devices with the Companion App. In YAML and templates you can also use notify service names, for example `notify.mobile_app_pixel_8`. |
| Title | `title` | `title` | Title of the notification. |
| Message | `message` | `message` | Text of the notification. |

### Image / Video

| Field | YAML key | Sent as | Description |
|---|---|---|---|
| Image from entity | `image_entity` | `image` | Camera or image entity to attach. |
| Freeze picture | `snapshot` | – | On (default): the picture is saved at send time. Off: the phone loads the live picture when the notification arrives. See [Freeze picture](#freeze-picture). |
| Send text first | `send_text_first` | 2 messages | Off by default. Sends the notification without the picture right away, then replaces it with the picture without a second sound. See [Send text first](#send-text-first). |
| iOS live view | `ios_live_view` | `entity_id` | iOS: shows the camera live stream when the notification is expanded. Cameras only. |
| Image or video from media | `media` | `image` or `video` | Picture or video from the media library. Videos are sent as `video`, everything else as `image`. |
| Image URL | `image_url` | `image` | Picture by URL, absolute or relative (like `/local/door.jpg`). Overrides the two fields above. |
| Video URL | `video_url` | `video` | Video by URL (mp4). |

### Priority & behaviour

| Field | YAML key | Sent as | Description |
|---|---|---|---|
| Priority | `priority` | see [Priority](#priority) | `low`, `normal` (default), `high` or `critical`. |
| TTL | `ttl` | `ttl` (Android) | Seconds the push service may hold the message back. `0` = deliver immediately or never. Overrides the TTL set by the priority. |
| Tag | `tag` | `tag` | Notifications with the same tag replace each other. Also needed to clear a notification. |
| Group | `group` | `group` | Groups notifications together. |
| Open on tap | `url` | `url` (iOS), `clickAction` (Android) | Dashboard path (for example `/lovelace/cameras`), a URL, or on Android also `app://…` and `entityId:…`. |
| Dismiss after | `timeout` | `timeout` (Android) | Removes the notification automatically after this time. |
| Buttons | `actions` | `actions` | Buttons in the notification, each with *Action ID*, *Button text* and optionally *Open URI*, *Text reply field*, *Destructive* (iOS) and *Requires unlock* (iOS). A press fires the event `mobile_app_notification_action` with the action ID. |

### Android only

| Field | YAML key | Sent as | Description |
|---|---|---|---|
| Channel | `channel` | `channel` | Notification channel. Sound and vibration are set per channel on the phone. |
| Sticky | `sticky` | `sticky` | Not dismissed when tapped. |
| Persistent | `persistent` | `persistent` | Cannot be swiped away. Needs a tag; remove it with *Clear notification*. |
| Alert once | `alert_once` | `alert_once` | Only sounds or vibrates the first time for this tag. |
| Android Auto | `car_ui` | `car_ui` | Also shows the notification in Android Auto. |
| Lock screen visibility | `visibility` | `visibility` | `public` (show everything), `private` (hide content) or `secret` (hide completely). |
| Color | `color` | `color` | Accent color, picked in the UI and sent as hex. |
| Status bar icon | `notification_icon` | `notification_icon` | MDI icon, for example `mdi:doorbell`. |
| Large icon URL | `icon_url` | `icon_url` | Picture shown as large icon. |
| Vibration pattern | `vibration_pattern` | `vibrationPattern` | Milliseconds, comma separated: pause, vibrate, pause, … |

### iOS only

| Field | YAML key | Sent as | Description |
|---|---|---|---|
| Subtitle | `subtitle` | `subtitle` | Subtitle below the title. |
| Sound | `sound` | `push.sound` | Name of the notification sound (`default` = standard sound). |
| App badge | `badge` | `push.badge` | Number on the app icon. |
| Critical volume | `critical_volume` | `push.sound.volume` | Volume for critical alerts (0–1). Only used with priority *Critical*. |

### Expert

| Field | YAML key | Sent as | Description |
|---|---|---|---|
| Additional data | `data` | merged into `data` | Raw Companion App `data:`. It is merged last and overrides all other fields. Use it for anything the fields don't cover, such as TTS messages, `command_*` or `push.category`. |

## Action: Clear notification (`mobile_notify.clear`)

| Field | YAML key | Description |
|---|---|---|
| Phones | `devices` | One or more devices with the Companion App. |
| Tag | `tag` | Tag of the notification to remove. Sends `clear_notification` with this tag. |

## Priority

| Priority | Android | iOS |
|---|---|---|
| Low | – | `interruption-level: passive` |
| Normal | – | `interruption-level: active` |
| High | `priority: high`, `ttl: 0` | `interruption-level: time-sensitive` |
| Critical | like High + `channel: alarm_stream` (bypasses Do Not Disturb) | critical alert with sound (`critical: 1`) |

A **TTL** you set yourself overrides the automatic `ttl: 0`. A **channel** you set yourself overrides `alarm_stream`.

## Freeze picture

Without this option Home Assistant only sends `/api/camera_proxy/...`, so the phone loads the picture when the notification arrives, possibly a few seconds too late.

With the option (on by default):

- The picture is saved right away in `config/.mobile_notify_snapshots/` under a random name.
- The phone gets a signed link (`/api/mobile_notify/snapshot/<name>?authSig=…`). Without the signature the link doesn't work.
- Files older than 2 days are deleted (checked hourly).
- If freezing fails (for example, the camera is offline), the notification is still sent, with the live picture and a warning in the log.

## Send text first

Getting a camera picture takes a moment, and the phone only shows the notification once the message with the picture has arrived. For a doorbell or an alarm, those seconds matter.

With *Send text first* turned on, one action sends two messages:

1. **Right away, without the picture.** The phone rings or vibrates as usual.
2. **With the picture, as soon as it is ready.** It replaces the first message (same tag) without a second sound or vibration.

Both messages use the *Tag* you set. Without a tag, a new one is created for each send, so every send shows a new notification.

Every new send rings again, even if the notification from the last one is still shown. Only the picture update is silent:

| | Android | iOS |
|---|---|---|
| 1st message | as set (priority, sound, …) | as set |
| 2nd message | `alert_once: true` | `interruption-level: passive`, `sound: none` |

Notes:

- Only works when a picture or video is attached. Without one, a single message is sent.
- If someone dismisses the first message before the picture arrives, the second one shows up as a new notification. On Android it then alerts again.
- Leave *Alert once* off, otherwise the first message of the next send is silent as well.
- A phone that fails the first message doesn't get the second one either. The error lists it.

```yaml
action: mobile_notify.send
data:
  devices: [8f1c0e...]
  title: Front door
  message: Someone rang the doorbell
  image_entity: camera.front_door
  send_text_first: true
  tag: doorbell
  priority: high
```

## Examples

What it looks like in YAML when you set it up in the UI.

### Doorbell with picture and button

```yaml
action: mobile_notify.send
data:
  devices:
    - 8f1c0e...   # device ID(s) from the device picker
  title: Front door
  message: Someone rang the doorbell
  image_entity: camera.front_door
  snapshot: true
  priority: high
  tag: doorbell
  url: /lovelace/cameras
  actions:
    - action: OPEN_DOOR
      title: Open door
```

To react to the button, use a trigger on the `mobile_app_notification_action` event with `action: OPEN_DOOR`.

### Critical alarm to two phones

```yaml
action: mobile_notify.send
data:
  devices: [8f1c0e..., 2b7d11...]
  title: Water alarm
  message: Water detected in the basement!
  priority: critical
  tag: water_alarm
  persistent: true
```

### Remove a notification again

```yaml
action: mobile_notify.clear
data:
  devices: [8f1c0e...]
  tag: water_alarm
```

### More ideas

- **Washing machine done:** priority *Low*, tag `washing_machine`; remove it with *Clear notification* once it has been emptied.
- **Motion in the garden:** attach a video from the media library (for example a Frigate recording).

## Supported devices

All devices running the official **Home Assistant Companion App** (Android, iPhone/iPad, Mac) with notifications enabled. Other notify services (Telegram, email, …) are not supported.

## Known limitations

- **Critical** on iPhone requires critical alerts to be allowed for the app.
- Android settings such as sound or importance belong to the **channel** and are only applied the first time a channel is used (this is how the Android app works).
- Signed picture links are valid for 2 days. The phone loads the picture when the notification arrives; if the phone is offline for longer than 2 days, the picture is missing.
- Renaming a phone in the Companion App changes `notify.mobile_app_<name>`. Nothing breaks if you picked the phone in the UI, but YAML that uses service names has to be updated.

## Troubleshooting

| Message | Fix |
|---|---|
| "action notify.mobile_app_… does not exist" | Allow notifications in the Companion App, open the app once, and restart Home Assistant if needed. |
| "… is not a Home Assistant companion app device" | Only pick phones that run the Companion App in the device picker. |
| "Sending failed: …" | Usually the daily push notification limit or no connection to the push service; the details are in the message. The other phones still get the notification. |
| Picture is missing | Look for "Snapshot of … failed" in the log. For *Image URL*, the phone must be able to reach the address. |

Debug log (shows the exact `data:` sent to each phone):

```yaml
logger:
  logs:
    custom_components.mobile_notify: debug
```

## Removal

1. Go to *Settings → Marketplace*, open *Mobile Notify*, then select *⋮ → Uninstall*. Select *Delete and uninstall* to remove the integration setup and the files in one step.
   - Manual installation: delete the integration under *Settings → Devices & services → Mobile Notify → ⋮ → Delete*, then delete the folder `config/custom_components/mobile_notify`.
2. Restart Home Assistant (a repair offers to do this for you).
3. Optionally delete the folder `config/.mobile_notify_snapshots`.

Update any automations that use `mobile_notify.send` before you remove it.
