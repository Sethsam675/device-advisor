# MediaTek BROM read — setup (Windows)

This is the **read-only** diagnosis layer for locked MediaTek phones. It reads the
exact **model, chipset, Android version and security patch** straight from the
phone's flash in BROM mode — the data that the MTP/AT modem read can't get on a
locked, newer Samsung (e.g. SM-A055F on a 2026 patch).

It uses **mtkclient** (open source, by bkerler) and the **UsbDk** USB driver.
Everything below is identification only — no writing, no flashing, no unlocking.

---

## 1. Install Python + git

- Python **3.9 or later** and git.
- Do **not** use the Microsoft Store build of Python (it breaks some installs).
  Install from python.org and tick **"Add Python to PATH"**.

## 2. Install WinFsp

mtkclient uses it for its FUSE features. Download and install from:
https://winfsp.dev/rel/

## 3. Install mtkclient

Open **Command Prompt** (WIN+R → `cmd`) and run:

```
git clone https://github.com/bkerler/mtkclient
cd mtkclient
pip install -r requirements.txt
pip install .
```

The last line (`pip install .`) puts the `mtk` command on your PATH, which is what
the Device Advisor agent looks for.

> If a wheel fails to build, install **Visual Studio Build Tools** → "Desktop
> development with C++" workload (MSVC v142 / VS 2019 or later), then retry.

## 4. Install the UsbDk driver

mtkclient talks to the BROM port through **UsbDk** (not Zadig).

- Download the **64-bit `.msi`** from: https://github.com/daynix/UsbDk/releases
- Install it.
- Test it: with a MediaTek phone in BROM mode (next step), run:
  ```
  UsbDkController -n
  ```
  You should see a device with **VID 0x0E8D, PID 0x0003** — that's the BROM port.

## 5. Put the phone in BROM / Preloader mode

The phone must be **off** first. Then, with the USB cable ready:

- **Key combo (no disassembly):** power off → hold **Volume Up + Volume Down** →
  plug in the USB cable while still holding. The phone shows nothing on screen;
  that's correct. Windows enumerates the BROM port for a few seconds.
- **Preloader (brief):** some phones expose the Preloader port (PID 0x2000) for ~1
  second when you just plug in a powered-off phone. BROM (PID 0x0003) is the
  reliable one.
- **Test point (if key combo doesn't work):** open the back, short the test point
  to ground while plugging in. Model-specific — only if the combo fails.

BROM mode is a short window. Have the read command (or the app button) ready.

## 6. Read it

Either:

- **In the Device Advisor app:** click **Read MediaTek (BROM)** while the phone is in
  BROM mode. The agent runs `mtk printgpt` and shows the chipset + build.prop fields.
- **Or from the command line**, inside the mtkclient folder:
  ```
  mtk printgpt
  ```
  This does the BROM handshake (which prints the detected SoC, e.g. MT6769 for a
  Helio G85) and reads the partition table. Read-only.

To pull the exact model/Android/patch from a locked phone, read the small
`vendor`/`system` boot property area (build.prop). mtkclient can dump a partition:
```
mtk r vbmeta vbmeta.img
```
(`printgpt` alone already confirms chipset + connection; partition reads get the
exact build fields.)

---

## Troubleshooting

- **Nothing on `UsbDkController -n`** → phone isn't in BROM, or UsbDk isn't installed.
  Re-do step 5; confirm the port appears in Device Manager as a MediaTek USB port.
- **mtkclient hangs at "Waiting for PreLoader"** → the phone booted past BROM. Pull
  the battery/cable, power off fully, retry the key combo.
- **`mtk` not found by the app** → make sure `pip install .` finished without error, or
  set an environment variable `MTKCLIENT_DIR` to your mtkclient folder.

## Scope

This reads device identity only. It does **not** bypass FRP, remove locks, or flash
firmware. It tells the technician which licensed tool and method to buy — which is
the whole point of Device Advisor.
