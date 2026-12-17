# Building the Windows app

This turns the agent + web app into a single **`DeviceAdvisor.exe`** (and, optionally, a
**`DeviceAdvisorSetup.exe`** installer). Run these steps **on a Windows PC** — a Windows executable
can only be built on Windows.

## What you get

`DeviceAdvisor.exe` is self-contained: double-clicking it starts the local agent, serves the web app
from inside the exe, and opens it in your browser at `http://127.0.0.1:8765/`. It works offline and
needs **no Python installed** on the technician's machine.

## 1. Build the exe

Requirements: **Python 3.8+** installed and on PATH (`python --version` should work).

From the repo's **root** folder:

```bat
build\build-windows.bat
```

This installs PyInstaller and produces **`dist\DeviceAdvisor.exe`**.

## 2. (Optional) bundle adb / fastboot

For Fastboot variables and full ADB property reads, the exe needs Google's `adb` and `fastboot`.
Either the technician installs platform-tools separately, **or** you ship them with the app:

- Put `adb.exe`, `fastboot.exe`, and their DLLs (`AdbWinApi.dll`, `AdbWinUsbApi.dll`) in a
  `platform-tools` folder **next to `DeviceAdvisor.exe`**, or
- Put that `platform-tools` folder in `build\platform-tools\` so the installer (step 3) includes it.

The agent automatically looks for `adb`/`fastboot` beside itself (or in a `platform-tools`
subfolder) before falling back to PATH.

> EDL (9008), MediaTek BROM/Preloader and Unisoc detection work **without** adb/fastboot — they use
> Windows' own USB enumeration.

## 3. (Optional) build the installer

For a proper Start-Menu + desktop install:

1. Install **Inno Setup**: https://jrsoftware.org/isinfo.php
2. Open `build\installer.iss` in Inno Setup and click **Compile** (or run `ISCC.exe installer.iss`).
3. Output: **`build\Output\DeviceAdvisorSetup.exe`** — give this to each technician.

## Icon

A Tech Revive icon (`build\icon.ico`) is included and already wired into both the exe build
(`--icon`) and the installer (`SetupIconFile`). To use your own, just replace `build\icon.ico` with
your own `.ico` of the same name (`icon-preview.png` shows the current one).

## Notes

- Windows SmartScreen may warn the first time an unsigned exe runs ("Windows protected your PC" →
  More info → Run anyway). To remove the warning you'd need a code-signing certificate.
- Antivirus sometimes flags fresh PyInstaller exes (false positive). Signing and submitting the exe
  to vendors clears this; for in-shop use, allow-listing it is enough.
