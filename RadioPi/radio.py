#!/usr/bin/env python3
"""Internetradio för Raspberry Pi 5 med ljud över Bluetooth.

Webbgränssnitt (Flask) + mpv för uppspelning + bluetoothctl för hörlurarna.
Ljudet går via PipeWire (standard i Raspberry Pi OS Bookworm), som automatiskt
routar till Bluetooth-hörlurarna när de är anslutna.
"""
import json
import os
import re
import socket
import subprocess
import threading
import time
from pathlib import Path

from flask import Flask, jsonify, request, send_from_directory

BASE = Path(__file__).resolve().parent
STATIONS_FILE = BASE / "stations.json"
STATE_FILE = Path(os.environ.get("RADIO_STATE", Path.home() / ".radio_state.json"))
SOCK = os.environ.get("RADIO_SOCK", f"/tmp/radio-mpv-{os.getuid()}.sock")
PORT = int(os.environ.get("RADIO_PORT", "8080"))
MAC_RE = re.compile(r"^([0-9A-F]{2}:){5}[0-9A-F]{2}$", re.I)

app = Flask(__name__, static_folder=str(BASE / "static"))
lock = threading.RLock()
mpv_proc = None
state = {"station": None, "volume": 60, "bt_mac": None}


# ---------- tillstånd ----------
def load_state():
    try:
        state.update(json.loads(STATE_FILE.read_text()))
    except (OSError, ValueError):
        pass


def save_state():
    try:
        STATE_FILE.write_text(json.dumps(state))
    except OSError:
        pass


def stations():
    return json.loads(STATIONS_FILE.read_text())


# ---------- mpv ----------
def mpv_cmd(*command):
    """Skicka ett kommando till mpv via IPC-socket och returnera svaret."""
    try:
        with socket.socket(socket.AF_UNIX) as s:
            s.settimeout(2)
            s.connect(SOCK)
            s.sendall((json.dumps({"command": list(command)}) + "\n").encode())
            buf = b""
            while b"\n" not in buf:
                chunk = s.recv(4096)
                if not chunk:
                    break
                buf += chunk
            return json.loads(buf.split(b"\n")[0])
    except (OSError, ValueError):
        return None


def mpv_get(prop):
    r = mpv_cmd("get_property", prop)
    return r.get("data") if r and r.get("error") == "success" else None


def stop():
    global mpv_proc
    with lock:
        if mpv_proc and mpv_proc.poll() is None:
            mpv_proc.terminate()
            try:
                mpv_proc.wait(3)
            except subprocess.TimeoutExpired:
                mpv_proc.kill()
        mpv_proc = None
        state["station"] = None
        save_state()


def play(idx):
    global mpv_proc
    st = stations()[idx]
    with lock:
        stop()
        if os.path.exists(SOCK):
            os.unlink(SOCK)
        mpv_proc = subprocess.Popen(
            ["mpv", "--no-video", "--really-quiet", "--no-terminal",
             f"--volume={state['volume']}", "--volume-max=100",
             f"--input-ipc-server={SOCK}",
             "--cache=yes", "--demuxer-max-bytes=4MiB",
             "--network-timeout=15", st["url"]],
            stdin=subprocess.DEVNULL)
        state["station"] = idx
        save_state()


def playing():
    return mpv_proc is not None and mpv_proc.poll() is None


# ---------- bluetooth ----------
def btctl(*args, timeout=20):
    try:
        r = subprocess.run(["bluetoothctl", *args], capture_output=True,
                           text=True, timeout=timeout)
        return r.stdout + r.stderr
    except (OSError, subprocess.TimeoutExpired) as e:
        return str(e)


def bt_devices():
    out = []
    for line in btctl("devices").splitlines():
        m = re.match(r"Device\s+(\S+)\s+(.*)", line)
        if m:
            mac, name = m.groups()
            info = btctl("info", mac)
            out.append({
                "mac": mac, "name": name,
                "connected": "Connected: yes" in info,
                "paired": "Paired: yes" in info,
            })
    return out


def bt_connected(mac):
    return "Connected: yes" in btctl("info", mac)


def bt_connect(mac):
    if not MAC_RE.match(mac):
        return False
    btctl("power", "on")
    btctl("agent", "on")
    if "Paired: yes" not in btctl("info", mac):
        btctl("pair", mac, timeout=30)
    btctl("trust", mac)
    btctl("connect", mac, timeout=30)
    ok = bt_connected(mac)
    if ok:
        state["bt_mac"] = mac
        save_state()
    return ok


def bt_watchdog():
    """Återanslut automatiskt till sparade hörlurar om anslutningen tappas."""
    while True:
        time.sleep(15)
        mac = state.get("bt_mac")
        if mac and not bt_connected(mac):
            if bt_connect(mac):
                # Starta om strömmen så den hamnar på hörlurarna.
                idx = state.get("station")
                if idx is not None and not playing():
                    play(idx)


# ---------- API ----------
@app.get("/")
def index():
    return send_from_directory(app.static_folder, "index.html")


@app.get("/api/status")
def api_status():
    bt = state.get("bt_mac")
    return jsonify(
        stations=[s["name"] for s in stations()],
        station=state["station"] if playing() else None,
        playing=playing(),
        title=mpv_get("media-title") if playing() else None,
        volume=state["volume"],
        bt_mac=bt,
        bt_connected=bt_connected(bt) if bt else False,
    )


@app.post("/api/play")
def api_play():
    idx = int(request.json["index"])
    if not 0 <= idx < len(stations()):
        return jsonify(error="ogiltig kanal"), 400
    play(idx)
    return jsonify(ok=True)


@app.post("/api/stop")
def api_stop():
    stop()
    return jsonify(ok=True)


@app.post("/api/volume")
def api_volume():
    vol = max(0, min(100, int(request.json["volume"])))
    state["volume"] = vol
    save_state()
    if playing():
        mpv_cmd("set_property", "volume", vol)
    return jsonify(ok=True)


@app.get("/api/bt/devices")
def api_bt_devices():
    return jsonify(bt_devices())


@app.post("/api/bt/scan")
def api_bt_scan():
    btctl("power", "on")
    btctl("--timeout", "8", "scan", "on", timeout=15)
    return jsonify(bt_devices())


@app.post("/api/bt/connect")
def api_bt_connect():
    mac = request.json["mac"]
    return jsonify(ok=bt_connect(mac))


@app.post("/api/bt/disconnect")
def api_bt_disconnect():
    mac = state.get("bt_mac")
    if mac:
        state["bt_mac"] = None  # sluta återansluta automatiskt
        save_state()
        btctl("disconnect", mac)
    return jsonify(ok=True)


if __name__ == "__main__":
    load_state()
    mac = state.get("bt_mac")
    if mac:
        bt_connect(mac)
    threading.Thread(target=bt_watchdog, daemon=True).start()
    app.run(host="0.0.0.0", port=PORT, threaded=True)
