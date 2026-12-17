# Device Advisor

A web-based **USB device triage and unlock-tool recommender** for phone-repair technicians.
Plug in an Android phone, and the app identifies it, works out the right **licensed tool** and
**method** for the job, flags whether it needs remote support, and logs the job with a
proof-of-ownership record.

Built by **Tech Revive Developers** (Papua New Guinea).

> **Scope.** This tool *recommends licensed software and documents the workflow* — it does not
> itself unlock, flash, or bypass anything. Use it only on devices the customer owns or is
> authorised to service. FRP and account locks are anti-theft features.

---

## What it does

- **Detects the device over USB** — brand, often model/serial, and the current mode:
  Google/FRP lock screen, normal (MTP), ADB (USB debugging), or Fastboot/bootloader.
- **Recommends tools and a method** — matches the device (brand + chipset + lock type +
  Android version) to the right licensed tools, ranks repair-shop-grade options first, and
  shows the service mode, general process, a difficulty rating, and a **needs-remote-support** flag.
- **Logs jobs** — saves each job with customer, **proof of ownership**, license/credit cost, and a
  remote-support flag. Exports to **CSV** for your follow-up pipeline.
- **Editable tool database** — a researched starter list you edit (as JSON) to match the tools and
  prices you actually use.

---

## Two ways to run it

### Phase 1 — browser only (no install)
Uses the **WebUSB API** in Chrome/Edge to read a phone's USB identity directly. Works on any
HTTPS host, including GitHub Pages. Identity-level detection works in **every** mode (even a locked
FRP screen); Fastboot variables and ADB properties are read when the phone is in those modes.

### Phase 2 — local agent (more power)
A small read-only Python helper (`agent/device-agent.py`) that runs on the technician's PC and adds:
- **Fastboot** variables via the `fastboot` binary
- **Full ADB properties** via the `adb` binary
- **Qualcomm EDL (9008)**, **MediaTek BROM/Preloader**, and **Unisoc** detection via USB enumeration

The agent serves a localhost JSON API (and can serve this web app from the same origin, which
avoids all browser CORS/mixed-content issues). It is **detection only** — no flashing or unlocking.

---

## Quick start (browser version)

1. Put `index.html` in this repo (done) and enable GitHub Pages:
   **Settings → Pages → Deploy from a branch → `main` / `/ (root)`**.
2. Open `https://<your-user>.github.io/device-advisor/` in **Chrome or Edge on desktop**.
3. Plug in a phone and click **Connect device**.

> WebUSB needs **HTTPS** and a **Chromium** browser (Chrome, Edge, Opera). It does not work in
> Firefox/Safari or inside a sandboxed preview. `http://localhost` also counts as a secure context
> for local testing.

---

## Running the local agent

**Requirements:** Python 3.8+, and (optional but recommended) Android platform-tools on PATH so
`adb` and `fastboot` work.

```bash
python3 agent/device-agent.py
```

Then either:

- open **`http://127.0.0.1:8765/`** — the app served locally, full features, no browser blocking; or
- keep using the GitHub Pages site, set the **Agent URL** on the Scan tab to `http://127.0.0.1:8765`,
  and click **Connect agent**.

Options:

```bash
python3 agent/device-agent.py --port 9000     # choose a port
python3 agent/device-agent.py --webroot .      # serve the web app from this folder
```

The agent binds to `127.0.0.1` only (not exposed on the network) and responds to:

| Endpoint      | Returns                                                        |
|---------------|----------------------------------------------------------------|
| `/api/ping`   | agent version, platform, whether `adb`/`fastboot` are present  |
| `/api/scan`   | normalised list of detected devices (mode + properties)        |
| `/api/usb`    | raw USB vendor/product IDs seen                                 |

---

## Package as a Windows app (.exe)

The agent can be bundled into a single **`DeviceAdvisor.exe`** that includes the web app, starts the
server, and opens the browser automatically — no Python needed on the technician's PC, works offline.
Build it on a Windows machine with `build\build-windows.bat`, and optionally wrap it in a
`DeviceAdvisorSetup.exe` installer with `build\installer.iss`. Full steps: [`build/README.md`](build/README.md).

## Project structure

```
device-advisor/
├── index.html            # the web app (Phase 1 + agent integration)
├── agent/
│   └── device-agent.py   # Phase 2 local agent (read-only detection)
├── build/                # Windows .exe + installer build kit
│   ├── build-windows.bat
│   ├── installer.iss
│   └── README.md
└── README.md
```

---

## Notes

- The browser's **ADB full-props** button loads `ya-webadb` from a CDN. If that library's API
  changes, only that one button is affected — the rest of the app is self-contained. Update the
  `esm.sh` version pin in `index.html` if needed.
- All data (jobs, edited tool database) is stored in the browser on the technician's machine.
  Export the job log regularly as a backup.
