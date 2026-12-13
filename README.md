# Mobile Notify

> Test project: a custom integration for Home Assistant.

One action for phone notifications through the Home Assistant Companion App, **set up entirely with UI selectors instead of YAML `data:`**.

Behind the scenes it calls the existing `notify.mobile_app_*` actions and builds the matching `data:` for each phone (Android or iOS).

## Actions

### `mobile_notify.send`: Send notification to phones

| Section | Fields |
|---|---|
| Basics | **Phones** (one or more Companion App devices), title, message |
| Image / Video | Image from a camera or image entity, *Freeze picture* (snapshot taken at send time), iOS live view, image or video from the media library, image URL, video URL |
| Priority & behaviour | Priority (Low / Normal / High / Critical), TTL, tag, group, open on tap, dismiss after, buttons |
| Android only | Channel, sticky, persistent, alert once, Android Auto, lock screen visibility, color, status bar icon, large icon URL, vibration pattern |
| iOS only | Subtitle, sound, app badge, critical volume |
| Expert | Additional raw `data:` (overrides everything else) |

**What the priority does:**

| Priority | Android | iOS |
|---|---|---|
| Low | – | `interruption-level: passive` |
| Normal | – | `interruption-level: active` |
| High | `priority: high`, `ttl: 0` | `interruption-level: time-sensitive` |
| Critical | like High + `channel: alarm_stream` (bypasses Do Not Disturb) | critical alert with sound (`critical: 1`) |

A **TTL** you set yourself overrides the automatic `ttl: 0`.

**Freeze picture:** Without this option Home Assistant only sends `/api/camera_proxy/...`, so the phone loads the picture when the notification arrives, possibly a few seconds too late. With the option (on by default) the picture is saved right away in `config/.mobile_notify_snapshots/` and sent as a signed URL. Files are deleted after 2 days (checked hourly). If freezing fails (for example, the camera is offline), the notification is still sent, with the live picture and a warning in the log.

### `mobile_notify.clear`: Clear notification

Phones + tag → sends `clear_notification`.

## Installation

**Marketplace (Home Assistant 2026.11 and later):**

1. Go to *Settings → Marketplace*.
2. In the upper-right corner, select *Add from link*.
3. Enter `wendevlin/home-assistant-mobile-notify-ui-action` and select *Add*. The Marketplace asks you to connect GitHub first if you haven't yet.
4. Open the repository in the list and select *Install*. The setup page of the integration opens when the installation is done.

Updates then show up under *Settings → Updates*.

**HACS (before 2026.11):** *HACS → ⋮ → Custom repositories* → `https://github.com/wendevlin/home-assistant-mobile-notify-ui-action`, type *Integration* → install → restart Home Assistant.

**Manual:** Copy the folder `custom_components/mobile_notify` to `config/custom_components/` and restart Home Assistant.

If the setup page doesn't open by itself: *Settings → Devices & services → Add integration → Mobile Notify*.

## Example (what it looks like in YAML when you set it up in the UI)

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

In YAML and templates you can use notify service names instead of device IDs, for example `devices: [notify.mobile_app_pixel_8]`.

To react to button presses, use a trigger on the `mobile_app_notification_action` event as usual.

## Use cases

- **Doorbell:** frozen picture from the door camera, priority *High*, an "Open door" button.
- **Alarm system / water leak sensor:** priority *Critical*, so it gets through even with Do Not Disturb on.
- **Washing machine done:** priority *Low*, tag `washing_machine`; remove it with `mobile_notify.clear` once it has been emptied.
- **Motion in the garden:** attach a video from the media library (for example a Frigate recording).

### Example: critical alarm to two phones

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

### Example: remove a notification again

```yaml
action: mobile_notify.clear
data:
  devices: [8f1c0e...]
  tag: water_alarm
```

## Supported devices

All devices running the official **Home Assistant Companion App** (Android, iPhone/iPad, Mac) with notifications enabled. Other notify services (Telegram, email, …) are not supported.

## Known limitations

- The fields cover the Companion App features you need most often. Anything else (for example TTS messages, `command_*`, `push.category`) goes through *Expert → Additional data*.
- **Critical** on iPhone requires critical alerts to be allowed for the app. On Android, *Critical* uses the `alarm_stream` channel; a channel you set in the *Channel* field takes precedence.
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

## Notes

- A phone only works if notifications are enabled in the Companion App (otherwise `notify.mobile_app_<name>` does not exist, and the action reports this with a clear error message).
- Android-only fields are not sent to iPhones, and vice versa.
- The UI is available in English and German.
- Tested with Home Assistant 2026.2 (hassfest, `mypy --strict`, 21 tests, 99% coverage).

## License

[MIT](LICENSE)
