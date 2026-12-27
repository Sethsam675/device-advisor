#!/usr/bin/env python3
"""
Tech Revive Developers - Device Advisor : Local Agent (Phase 2)
================================================================

A small, READ-ONLY detection helper that runs on a technician's PC and gives
the Device Advisor web app the device information a browser cannot reach on
its own:

  * Fastboot variables        (via the `fastboot` binary)
  * Full ADB properties       (via the `adb` binary)
  * Qualcomm EDL (9008) mode   (via USB enumeration)
  * MediaTek BROM / Preloader  (via USB enumeration, vendor 0e8d)
  * Unisoc / SPD download mode (via USB enumeration, vendor 1782)

It exposes a tiny JSON API on 127.0.0.1 (localhost only) and can also serve
the Device Advisor web page from the same origin, which avoids any browser
CORS / mixed-content issues.

SCOPE / SAFETY
--------------
This agent ONLY DETECTS devices. It does not flash, erase, bypass, or unlock
anything. It shells out to the standard Google platform-tools (`adb`,
`fastboot`) for read commands and lists USB devices using the operating
system's own tools. Use it only on devices you own or are authorised to
service.

REQUIREMENTS
------------
  * Python 3.8+
  * (Optional) Android platform-tools on PATH for `adb` / `fastboot` reads.
    Without them, USB-mode detection (EDL / BROM / Preloader / fastboot by ID)
    still works.

USAGE
-----
  python3 device-agent.py                 # serve on http://127.0.0.1:8765
  python3 device-agent.py --port 9000     # choose a port
  python3 device-agent.py --webroot ..    # serve index.html from parent folder

Then either:
  * open  http://127.0.0.1:8765/  (the web app, served locally, full features), or
  * open your GitHub Pages site and point its "Agent URL" at http://127.0.0.1:8765
"""

import argparse
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

VERSION = "1.0.0"
DEFAULT_PORT = 8765

# ---- USB vendor IDs (brand) --------------------------------------------------
VENDORS = {
    0x04e8: "Samsung", 0x18d1: "Google / Android", 0x12d1: "Huawei / Honor",
    0x2717: "Xiaomi", 0x22d9: "OPPO / Realme / OnePlus", 0x2a70: "OnePlus",
    0x2d95: "Vivo", 0x22b8: "Motorola", 0x1004: "LG", 0x0fce: "Sony",
    0x0bb4: "HTC", 0x0b05: "Asus", 0x19d2: "ZTE", 0x17ef: "Lenovo",
    0x2e04: "Nokia / HMD", 0x05c6: "Qualcomm", 0x0e8d: "MediaTek",
    0x1782: "Spreadtrum / Unisoc", 0x29a9: "Transsion (Tecno/Infinix/itel)",
}

# ---- ro.board.platform / hardware -> chipset family -------------------------
QUALCOMM_PLATFORMS = {
    "msmnile", "kona", "lahaina", "taro", "kalama", "pineapple", "bengal",
    "holi", "trinket", "sdm660", "sdm845", "lito", "atoll", "sm6150", "parrot",
}
def chipset_from_platform(platform_str, hardware_str):
    s = (platform_str or "").lower() + " " + (hardware_str or "").lower()
    if s.startswith("mt") or "mt65" in s or "mt67" in s or "mt68" in s or "mediatek" in s:
        return "mediatek"
    if "exynos" in s or "universal" in s or "s5e" in s:
        return "exynos"
    if "kirin" in s or "hi36" in s or "hi stes" in s:
        return "kirin"
    if s.strip().startswith("ums") or s.strip().startswith("sp") or "unisoc" in s or "spreadtrum" in s:
        return "unisoc"
    if "qcom" in s or "qualcomm" in s or any(p in s for p in QUALCOMM_PLATFORMS):
        return "qualcomm"
    if s.strip().startswith("mt"):
        return "mediatek"
    return "auto"


def run(cmd, timeout=15):
    """Run a command; never raise. Returns (returncode, stdout, stderr)."""
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return p.returncode, p.stdout or "", p.stderr or ""
    except FileNotFoundError:
        return 127, "", "not found"
    except subprocess.TimeoutExpired:
        return 124, "", "timeout"
    except Exception as e:  # pragma: no cover - defensive
        return 1, "", str(e)


def app_dir():
    """Folder the app runs from (the exe's folder when frozen, else the script's)."""
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.abspath(__file__))


def tool_path(name):
    """Resolve adb/fastboot: prefer a copy shipped beside the app (or in a
    'platform-tools' subfolder next to it), else fall back to PATH."""
    exe = name + (".exe" if os.name == "nt" else "")
    for d in (app_dir(), os.path.join(app_dir(), "platform-tools")):
        cand = os.path.join(d, exe)
        if os.path.isfile(cand):
            return cand
    return shutil.which(name)


def have(tool):
    return tool_path(tool) is not None


# ---- USB enumeration (cross-platform, OS tools only) ------------------------
def list_usb():
    """Return a list of {vid, pid, name} for connected USB devices."""
    system = platform.system()
    devices = []
    try:
        if system == "Windows":
            ps = ("Get-PnpDevice -PresentOnly | "
                  "Where-Object {$_.InstanceId -like 'USB*'} | "
                  "ForEach-Object { $_.InstanceId + [char]9 + $_.FriendlyName }")
            rc, out, _ = run(["powershell", "-NoProfile", "-Command", ps], timeout=20)
            for line in out.splitlines():
                m = re.search(r"VID_([0-9A-Fa-f]{4})&PID_([0-9A-Fa-f]{4})", line)
                if m:
                    name = line.split("\t", 1)[1].strip() if "\t" in line else ""
                    devices.append({"vid": int(m.group(1), 16), "pid": int(m.group(2), 16), "name": name})
        elif system == "Linux":
            rc, out, _ = run(["lsusb"], timeout=10)
            for line in out.splitlines():
                m = re.search(r"ID\s+([0-9a-fA-F]{4}):([0-9a-fA-F]{4})\s*(.*)", line)
                if m:
                    devices.append({"vid": int(m.group(1), 16), "pid": int(m.group(2), 16),
                                    "name": m.group(3).strip()})
        elif system == "Darwin":
            rc, out, _ = run(["system_profiler", "SPUSBDataType"], timeout=25)
            pid = vid = None
            for line in out.splitlines():
                mp = re.search(r"Product ID:\s*0x([0-9a-fA-F]+)", line)
                mv = re.search(r"Vendor ID:\s*0x([0-9a-fA-F]+)", line)
                if mp:
                    pid = int(mp.group(1), 16)
                if mv:
                    vid = int(mv.group(1), 16)
                    if pid is not None:
                        devices.append({"vid": vid, "pid": pid, "name": ""})
                        pid = vid = None
    except Exception:
        pass
    # de-duplicate (prefer an entry that carries a friendly name)
    merged = {}
    for d in devices:
        key = (d["vid"], d["pid"])
        if key not in merged or (not merged[key]["name"] and d["name"]):
            merged[key] = d
    return list(merged.values())


def classify_usb(vid, pid):
    """Return (mode_id, mode_label) for a raw USB vid/pid, or None if not a
    recognised Android service mode."""
    if vid == 0x05c6 and pid == 0x9008:
        return "edl", "Qualcomm EDL (9008)"
    if vid == 0x05c6 and pid in (0x900e, 0x9006):
        return "edl", "Qualcomm EDL (%04x)" % pid
    if vid == 0x0e8d and pid == 0x0003:
        return "mtk-brom", "MediaTek BROM"
    if vid == 0x0e8d and pid == 0x2000:
        return "mtk-preloader", "MediaTek Preloader"
    if vid == 0x0e8d:
        return "mtk", "MediaTek service mode"
    if vid == 0x1782:
        return "unisoc", "Unisoc / SPD download"
    return None


# ---- adb ---------------------------------------------------------------------
def adb_devices():
    if not have("adb"):
        return []
    rc, out, _ = run([tool_path("adb"), "devices"], timeout=10)
    out_devs = []
    for line in out.splitlines()[1:]:
        parts = line.split()
        if len(parts) >= 2:
            out_devs.append({"serial": parts[0], "state": parts[1]})
    return out_devs


def adb_props(serial):
    rc, out, _ = run([tool_path("adb"), "-s", serial, "shell", "getprop"], timeout=20)
    props = {}
    for m in re.finditer(r"^\[(.+?)\]:\s*\[(.*?)\]\s*$", out, re.MULTILINE):
        props[m.group(1)] = m.group(2)
    return props


def adb_setting(serial, scope, key):
    """Read one Android 'settings' value; '' if unset/null."""
    rc, out, _ = run([tool_path("adb"), "-s", serial, "shell", "settings", "get", scope, key], timeout=10)
    v = (out or "").strip()
    return "" if v.lower() in ("", "null") else v


_MARKETNAME_KEYS = (
    "ro.product.marketname", "ro.vendor.product.marketname", "ro.product.vendor.marketname",
    "ro.config.marketing_name", "ro.product.odm.marketname",
)
def friendly_name(props):
    """Best human-facing device name from props: marketing name, else model."""
    for k in _MARKETNAME_KEYS:
        if props.get(k):
            return props[k]
    return props.get("ro.product.model") or ""


# ---- fastboot ----------------------------------------------------------------
def fastboot_devices():
    if not have("fastboot"):
        return []
    rc, out, _ = run([tool_path("fastboot"), "devices"], timeout=10)
    devs = []
    for line in out.splitlines():
        parts = line.split()
        if parts:
            devs.append(parts[0])
    return devs


def fastboot_vars(serial=None):
    cmd = [tool_path("fastboot")] + (["-s", serial] if serial else []) + ["getvar", "all"]
    rc, out, err = run(cmd, timeout=20)
    text = (out or "") + "\n" + (err or "")  # fastboot prints to stderr
    vars_ = {}
    for m in re.finditer(r"(?:\(bootloader\)\s*)?([\w\-.]+):\s*(.*)", text):
        k, v = m.group(1).strip(), m.group(2).strip()
        if k and k != "all":
            vars_[k] = v
    return vars_


# ---- scan (normalised output the web app understands) -----------------------
def scan():
    found = []

    # 1) adb devices (full props when authorised)
    for d in adb_devices():
        serial, state = d["serial"], d["state"]
        if state == "device":
            p = adb_props(serial)
            found.append({
                "source": "adb", "mode": "adb", "mode_label": "ADB (USB debugging)",
                "brand": p.get("ro.product.manufacturer") or p.get("ro.product.brand") or "",
                "device_name": friendly_name(p),
                "user_name": adb_setting(serial, "global", "device_name")
                             or adb_setting(serial, "secure", "bluetooth_name"),
                "model": p.get("ro.product.model") or "",
                "serial": serial,
                "android": p.get("ro.build.version.release") or "",
                "security_patch": p.get("ro.build.version.security_patch") or "",
                "chipset": chipset_from_platform(p.get("ro.board.platform"), p.get("ro.hardware")),
                "chipset_raw": p.get("ro.board.platform") or p.get("ro.hardware") or "",
                "raw": {k: p.get(k, "") for k in (
                    "ro.product.manufacturer", "ro.product.model", "ro.product.device",
                    "ro.build.version.release", "ro.build.version.security_patch",
                    "ro.board.platform", "ro.hardware", "ro.product.cpu.abi")},
            })
        else:
            found.append({
                "source": "adb", "mode": "adb-" + state,
                "mode_label": "ADB (%s)" % state, "serial": serial,
                "brand": "", "model": "", "android": "", "chipset": "auto", "raw": {},
            })

    # 2) fastboot devices
    for serial in fastboot_devices():
        v = fastboot_vars(serial)
        product = v.get("product", "")
        found.append({
            "source": "fastboot", "mode": "fastboot", "mode_label": "Fastboot / bootloader",
            "brand": "", "device_name": product, "model": product, "serial": serial,
            "android": "", "unlocked": v.get("unlocked", ""),
            "chipset": chipset_from_platform(product, ""),
            "chipset_raw": product,
            "raw": v,
        })

    # 3) raw USB modes adb/fastboot can't see (EDL / BROM / Preloader / Unisoc)
    for u in list_usb():
        cl = classify_usb(u["vid"], u["pid"])
        if cl:
            mode_id, mode_label = cl
            chip = ("qualcomm" if mode_id == "edl"
                    else "mediatek" if mode_id.startswith("mtk")
                    else "unisoc" if mode_id == "unisoc" else "auto")
            found.append({
                "source": "usb", "mode": mode_id, "mode_label": mode_label,
                "brand": VENDORS.get(u["vid"], "Unknown (0x%04x)" % u["vid"]),
                "device_name": u.get("name", ""), "model": u.get("name", ""), "serial": "",
                "android": "", "chipset": chip,
                "chipset_raw": "", "raw": {"vid": "0x%04x" % u["vid"], "pid": "0x%04x" % u["pid"]},
            })

    return found


# ---- Samsung read-only info over the MTP modem (AT commands) ----------------
# Samsung exposes a CDC-ACM modem as a 2nd USB config in MTP mode, even when
# locked / without USB debugging. AT+DEVCONINFO returns model, firmware, IMEI, SN.
# This is READ-ONLY identification. It does NOT touch lock state.
def have_pyserial():
    try:
        import serial  # noqa: F401
        return True
    except Exception:
        return False


def _parse_devconinfo(raw):
    """Parse 'KEY(VALUE)' pairs out of an AT+DEVCONINFO reply."""
    info = {}
    for m in re.finditer(r"([A-Z0-9_]+)\(([^)]*)\)", raw or ""):
        info[m.group(1)] = m.group(2).strip()
    return info


def _decode_samsung_fw(ver):
    """From a Samsung AP/PDA build (e.g. A325FXXSCDYB2) derive the Android
    version and an approximate build date (YYYY-MM). The build date approximates
    the security-patch month (can differ by ~a month); the Android letter is
    reliable. Returns (android, yyyy_mm)."""
    if not ver:
        return ("", "")
    ap = re.sub(r"[^A-Z0-9]", "", ver.split("/")[0].strip().upper())
    if len(ap) < 4:
        return ("", "")
    andr_c, year_c, month_c = ap[-4], ap[-3], ap[-2]
    android = ""
    if "A" <= andr_c <= "Z":
        v = ord(andr_c) - ord("A") + 10          # A=10, B=11, ... E=14 (Android 14)
        if 10 <= v <= 20:
            android = str(v)
    date = ""
    if "A" <= year_c <= "Z" and "A" <= month_c <= "L":
        year = 2018 + (ord(year_c) - ord("R"))   # R=2018, S=2019 ... Y=2025
        month = ord(month_c) - ord("A") + 1      # A=Jan ... L=Dec
        if 2015 <= year <= 2035:
            date = "%04d-%02d" % (year, month)
    return (android, date)


def list_serial_ports():
    try:
        from serial.tools import list_ports
    except Exception:
        return []
    out = []
    for p in list_ports.comports():
        out.append({"device": p.device, "vid": getattr(p, "vid", None),
                    "pid": getattr(p, "pid", None),
                    "desc": getattr(p, "description", "") or "",
                    "hwid": getattr(p, "hwid", "") or ""})
    return out


def _clean_at(raw):
    """Pull the useful line out of an AT reply, dropping echo/OK/ERROR noise."""
    for line in (raw or "").splitlines():
        t = line.strip()
        if not t or t.upper() in ("OK", "ERROR") or t.upper().startswith("AT"):
            continue
        if "CME ERROR" in t.upper() or "NOT_ALLOWED" in t.upper():
            continue
        return t
    return ""


def _at_query(ser, cmd, wait=1.5):
    """Send one AT command, accumulate the reply for `wait` seconds."""
    import time
    try:
        ser.reset_input_buffer()
    except Exception:
        pass
    ser.write((cmd + "\r").encode())
    buf = b""
    end = time.time() + wait
    while time.time() < end:
        n = getattr(ser, "in_waiting", 0)
        if n:
            buf += ser.read(n)
            if buf.rstrip().endswith((b"OK", b"ERROR")):
                break
        else:
            time.sleep(0.08)
    return buf.decode("latin-1", "ignore")


def samsung_at_read():
    """Read Samsung device info over the modem AT port (read-only). Returns rich
    diagnostics on failure so the exact port/reply can be inspected."""
    try:
        import serial
    except Exception:
        return {"ok": False, "error": "pyserial is not installed on the agent.", "need": "pyserial"}

    ports = list_serial_ports()
    if not ports:
        return {"ok": False, "error": ("No serial/COM ports found. Install the Samsung USB driver "
                "and connect the phone in MTP mode."), "ports": ports}

    def is_candidate(p):
        s = (p["desc"] + " " + p["hwid"]).lower()
        return (p["vid"] == 0x04e8 or "04e8" in s or "samsung" in s
                or "modem" in s or "acm" in s or "cdc" in s)

    tried = [p for p in ports if is_candidate(p)] or ports  # fall back to all ports
    attempts = []
    for p in tried:
        dev = p["device"]
        rec = {"port": dev, "desc": p["desc"]}
        try:
            with serial.Serial(dev, 115200, timeout=1) as s:
                try:
                    s.dtr = True
                    s.rts = True
                except Exception:
                    pass
                rec["at"] = _at_query(s, "AT", 1.0).strip()
                _at_query(s, "ATE0", 0.5)
                devcon = _at_query(s, "AT+DEVCONINFO", 3.0)
                blocked = bool(re.search(r"NOT_ALLOWED|CME ERROR|PACM", devcon, re.I))
                rec["blocked"] = blocked
                # Fallback: basic 3GPP identity commands. These are in Samsung's AT
                # whitelist far more often than the proprietary DEVCONINFO, so a newer
                # phone (A05 on a 2026 patch) that refuses DEVCONINFO may still answer
                # these. Read-only; they change nothing on the phone.
                basics = {}
                if "DEVCONINFO" not in devcon and "MODEL" not in devcon and "MN(" not in devcon:
                    # Read-only identity commands. Serial replies can arrive late and
                    # cross into the next read, so we DON'T trust the per-command label;
                    # everything is captured into one blob and parsed by pattern below.
                    for cmd in ("AT+CGMM", "AT+CGSN", "AT+CGMR", "AT+GMR", "ATI"):
                        r = _at_query(s, cmd, 1.5)
                        if r.strip():
                            basics[cmd] = r.strip()
                rec["raw"] = (devcon + "\n" + "\n".join(
                    f"{k}: {v}" for k, v in basics.items() if v)).strip()[:6000]
            info = _parse_devconinfo(devcon)
            # Samsung DEVCONINFO uses MN() for the model number (not MODEL()).
            model = info.get("MODEL") or info.get("MN") or info.get("MODEL_NAME") or ""
            src = "devconinfo"
            fw = info.get("VER") or info.get("SWVER") or ""
            bdate = ""
            if not model and basics:
                src = "basic-3gpp"
                blob = rec["raw"].upper()
                # Model: an SM-/GT- code anywhere in the replies.
                mm = re.search(r"\b((?:SM|GT|SCV|SCG|SC)-[A-Z0-9]+)\b", blob)
                if mm:
                    model = mm.group(1)
                # Firmware (AP version): a Samsung build token. This is the most
                # reliable field — AT+CGMR often answers even when the model/IMEI
                # commands are blocked by the whitelist. Prefer a token starting with
                # the model root (A055F from SM-A055F); else a generic build shape.
                root = re.sub(r"^(SM|GT|SCV|SCG|SC)-", "", model) if model else ""
                fwm = (re.search(r"\b(" + re.escape(root) + r"[A-Z0-9]{5,10})\b", blob)
                       if root else None)
                if not fwm:
                    fwm = re.search(r"\b([A-Z]\d{3}[A-Z][A-Z0-9]{5,10})\b", blob)
                if fwm:
                    fw = fwm.group(1)
                # When the model command was blocked but firmware came back, derive the
                # model from the firmware prefix: A055FXXSKDZK1 -> A055F -> SM-A055F.
                if not model and fw:
                    rm = re.match(r"^([A-Z]\d{3}[A-Z])", fw)
                    if rm:
                        model = "SM-" + rm.group(1)
                        src = "fw-derived"
                # Firmware build date, when AT+CGMR appends one (e.g. 2026/11/13 05:48).
                dm = re.search(r"\b(\d{4})[/-](\d{2})[/-](\d{2})\b", rec["raw"])
                if dm:
                    bdate = f"{dm.group(1)}-{dm.group(2)}-{dm.group(3)}"
            # IMEI: a bare 15-digit number anywhere in the replies (from AT+CGSN).
            imei = info.get("IMEI") or ""
            if not imei:
                im = re.search(r"\b(\d{15})\b", rec.get("raw", ""))
                if im:
                    imei = im.group(1)
            if model:
                _unused, patch = _decode_samsung_fw(fw)
                # Android version is NOT reliably encoded in the build string
                # (verified wrong on SM-A055F: decoded 13, real 15), so don't guess.
                return {"ok": True, "port": dev, "model": model, "source": src,
                        "firmware": fw, "android": "", "security_patch": patch,
                        "build_date": bdate, "imei": imei,
                        "sn": info.get("SN") or info.get("SERIAL") or info.get("SERIALNUM") or "",
                        "info": info, "raw": rec["raw"]}
            attempts.append(rec)
        except Exception as e:
            rec["error"] = str(e)
            attempts.append(rec)
            continue
    blocked_any = any(a.get("blocked") for a in attempts)
    if blocked_any:
        err = ("The phone answered but blocked the info command "
               "(+CME Error / NOT_ALLOWED). Newer Samsung firmware restricts AT reads "
               "on the open modem port. If you can reach Settings, turn on Developer "
               "options \u2192 '3GPP AT commands' and retry. For a locked phone, use the "
               "chipset read instead (this model reads over MediaTek BROM).")
    else:
        err = ("Found port(s) but no model came back (locked phone, wrong port, or "
               "firmware restricts AT).")
    return {"ok": False, "error": err, "blocked": blocked_any,
            "attempts": attempts, "ports": ports}


# ---- MediaTek BROM read (read-only, via mtkclient) --------------------------
# Wraps the open-source mtkclient to identify a MediaTek phone in BROM/Preloader
# mode and read device info (chipset, and build.prop fields where available).
# READ-ONLY identification. Install (Windows): git clone bkerler/mtkclient, then
# `pip install .` for the `mtk` command, plus the UsbDk driver for the BROM port
# (VID 0x0E8D, PID 0x0003). See build/mediatek-brom-setup.md.
def _mtk_cmd():
    # 1) a `mtk`/`mtkclient` console command on PATH (pip install .)
    for c in ("mtk", "mtkclient"):
        if shutil.which(c):
            return [c]
    # 2) a cloned repo: run `python mtk.py` from it. Look next to the app, in a
    #    ./mtkclient subfolder, the user's home, or a MTKCLIENT_DIR override.
    cands = []
    env = os.environ.get("MTKCLIENT_DIR")
    if env:
        cands.append(env)
    cands += [os.path.join(app_dir(), "mtkclient"), app_dir(),
              os.path.join(os.path.expanduser("~"), "mtkclient")]
    for d in cands:
        script = os.path.join(d, "mtk.py")
        if os.path.isfile(script):
            return [sys.executable, script]
    return None


def have_mtkclient():
    return _mtk_cmd() is not None


def mediatek_brom_read():
    cmd = _mtk_cmd()
    if not cmd:
        return {"ok": False, "need": "mtkclient",
                "error": "mtkclient is not installed on the agent (pip install mtkclient)."}
    # 'printgpt' performs the BROM handshake (which prints the detected SoC) and
    # reads the partition table. The phone must be in BROM/Preloader mode.
    rc, out, err = run(cmd + ["printgpt"], timeout=150)
    raw = ((out or "") + "\n" + (err or "")).strip()
    chip = ""
    m = re.search(r"\b(MT\d{3,4}[A-Z]?)\b", raw)
    if m:
        chip = m.group(1).upper()
    info = {}
    for key in ("Security Patch", "Version Release", "Android Version", "Android SDK",
                "Build ID", "Board Platform", "Product Model", "Product Brand",
                "Product Name", "Display ID", "hwcode", "HW code", "SOC ID"):
        mm = re.search(re.escape(key) + r"\s*[:=]\s*([^\n\r]+)", raw, re.IGNORECASE)
        if mm:
            info[key] = mm.group(1).strip()
    ok = bool(chip) or ("gpt" in raw.lower()) or bool(info)
    return {"ok": ok, "chipset_name": chip, "chipset": "mediatek" if ok else "",
            "info": info, "raw": raw[:6000],
            "error": "" if ok else ("No MediaTek device found in BROM/Preloader mode, or "
                     "mtkclient could not connect. Put the phone in BROM mode and check the "
                     "libusb/WinUSB driver. " + raw[-200:])}


# ---- HTTP server -------------------------------------------------------------
class Handler(BaseHTTPRequestHandler):
    webroot = None  # set at startup

    def _cors(self):
        origin = self.headers.get("Origin", "*")
        self.send_header("Access-Control-Allow-Origin", origin)
        self.send_header("Vary", "Origin")
        self.send_header("Access-Control-Allow-Methods", "GET, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "*")
        # Private Network Access preflight (Chrome public-page -> localhost)
        self.send_header("Access-Control-Allow-Private-Network", "true")

    def _json(self, obj, code=200):
        body = json.dumps(obj).encode("utf-8")
        self.send_response(code)
        self._cors()
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_OPTIONS(self):
        self.send_response(204)
        self._cors()
        self.end_headers()

    def do_GET(self):
        path = self.path.split("?", 1)[0]
        if path == "/api/ping":
            return self._json({
                "agent": "tech-revive-device-advisor", "version": VERSION,
                "platform": platform.system(), "python": platform.python_version(),
                "tools": {"adb": have("adb"), "fastboot": have("fastboot"),
                          "pyserial": have_pyserial(), "mtkclient": have_mtkclient()},
            })
        if path == "/api/samsung":
            try:
                return self._json(samsung_at_read())
            except Exception as e:
                return self._json({"ok": False, "error": str(e)}, 500)
        if path == "/api/mediatek":
            try:
                return self._json(mediatek_brom_read())
            except Exception as e:
                return self._json({"ok": False, "error": str(e)}, 500)
        if path == "/api/ports":
            return self._json({"ok": True, "ports": list_serial_ports()})
        if path == "/api/scan":
            try:
                return self._json({"ok": True, "devices": scan()})
            except Exception as e:
                return self._json({"ok": False, "error": str(e)}, 500)
        if path == "/api/usb":
            return self._json({"ok": True, "usb": list_usb()})
        # static files (optional)
        if self.webroot:
            return self._serve_static(path)
        return self._json({"error": "not found"}, 404)

    def _serve_static(self, path):
        if path == "/" or path == "":
            path = "/index.html"
        safe = os.path.normpath(path).lstrip("/\\")
        full = os.path.join(self.webroot, safe)
        if not os.path.abspath(full).startswith(os.path.abspath(self.webroot)):
            return self._json({"error": "forbidden"}, 403)
        if not os.path.isfile(full):
            return self._json({"error": "not found"}, 404)
        ctype = ("text/html" if full.endswith(".html")
                 else "text/css" if full.endswith(".css")
                 else "application/javascript" if full.endswith(".js")
                 else "application/octet-stream")
        try:
            with open(full, "rb") as f:
                body = f.read()
            self.send_response(200)
            self._cors()
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        except Exception as e:
            self._json({"error": str(e)}, 500)

    def log_message(self, fmt, *args):  # quieter console
        sys.stderr.write("  %s - %s\n" % (self.address_string(), fmt % args))


def main():
    ap = argparse.ArgumentParser(description="Device Advisor local agent (read-only).")
    ap.add_argument("--port", type=int, default=DEFAULT_PORT)
    ap.add_argument("--webroot", default=None,
                    help="Folder to serve the web app from (default: auto-detected).")
    ap.add_argument("--no-browser", action="store_true",
                    help="Do not open the web app in a browser automatically.")
    args = ap.parse_args()

    webroot = args.webroot
    if webroot is None:
        candidates = []
        if getattr(sys, "frozen", False):
            # PyInstaller onefile unpacks bundled data to _MEIPASS
            candidates.append(getattr(sys, "_MEIPASS", app_dir()))
            candidates.append(app_dir())
        else:
            candidates.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
            candidates.append(os.path.dirname(os.path.abspath(__file__)))
        for c in candidates:
            if c and os.path.isfile(os.path.join(c, "index.html")):
                webroot = c
                break
    Handler.webroot = os.path.abspath(webroot) if webroot else None

    srv = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    print("=" * 60)
    print(" Tech Revive Device Advisor - Local Agent v%s" % VERSION)
    print("=" * 60)
    print(" Listening on   : http://127.0.0.1:%d" % args.port)
    print(" adb present    : %s" % ("yes" if have("adb") else "NO (install platform-tools)"))
    print(" fastboot present: %s" % ("yes" if have("fastboot") else "NO (install platform-tools)"))
    if Handler.webroot:
        print(" Serving web app: %s" % Handler.webroot)
        print(" Open           : http://127.0.0.1:%d/" % args.port)
    else:
        print(" Web app        : not served here - set its Agent URL to the address above")
    print(" (read-only detection; Ctrl+C to stop)")
    print("=" * 60)
    url = "http://127.0.0.1:%d/" % args.port
    if Handler.webroot and not args.no_browser:
        threading.Timer(1.0, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")
        srv.server_close()


if __name__ == "__main__":
    main()
