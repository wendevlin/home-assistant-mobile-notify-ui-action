<img src="custom_components/mobile_notify/brand/icon.png" width="96" align="right" alt="">

# Mobile Notify

Send Home Assistant Companion App notifications to one or more phones, **set up entirely in the UI**: pick phones, attach a camera picture or video, choose a priority, add buttons. No YAML `data:` needed.

> Test project: a custom integration for Home Assistant.

## Installation

In Home Assistant, go to **Settings → Marketplace → Add from link**, paste this and select **Add**:

```
wendevlin/home-assistant-mobile-notify-ui-action
```

Then open **Mobile Notify** in the list and select **Install**. The Marketplace asks you to connect GitHub first if you haven't yet.

<details>
<summary>Other ways to install</summary>

**HACS (before Home Assistant 2026.11):** *HACS → ⋮ → Custom repositories*, add the repository above with type *Integration*, install, restart Home Assistant.

**Manual:** Copy `custom_components/mobile_notify` to `config/custom_components/`, restart Home Assistant, then add it under *Settings → Devices & services → Add integration → Mobile Notify*.

</details>

## What you get

Two actions you can use in automations and scripts:

- **Send notification to phones** (`mobile_notify.send`)
  - Phones, title, message
  - Image or video from a camera, image entity, the media library or a URL, with the picture frozen at send time
  - *Send text first*: the phone rings right away, the picture follows silently
  - Priority (Low / Normal / High / Critical), TTL, tag, group, open on tap, buttons
  - Android and iOS specific options in their own sections
- **Clear notification** (`mobile_notify.clear`): removes a notification by its tag.

Behind the scenes it calls the existing `notify.mobile_app_*` actions and builds the right `data:` for Android and iOS.

```yaml
action: mobile_notify.send
data:
  devices: [8f1c0e...]
  title: Front door
  message: Someone rang the doorbell
  image_entity: camera.front_door
  priority: high
```

📖 **[Documentation](DOCUMENTATION.md)**: every field, priority mapping, examples, limitations, troubleshooting and removal.

## License

[MIT](LICENSE)
