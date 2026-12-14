#!/usr/bin/env python3
"""HelpBand Signal Match — Exhibition Booth Game Backend.

Mendukung 4 sumber sinyal real-time untuk game pameran:
1. Gelang HelpBand via USB Serial (50 Hz)
2. Gelang HelpBand via Wi-Fi TCP (192.168.4.1:5000)
3. HP Cadangan via halaman /phone (DeviceMotion API -> POST /api/phone_sample)
4. Mode Simulasi (untuk uji cepat di laptop)

Jalankan:
  npm run game:booth
"""

from __future__ import annotations

import argparse
import json
import math
import queue
import socket
import ssl
import sys
import threading
import time
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

try:
    import serial
    import serial.tools.list_ports as serial_list_ports
except ImportError:
    serial = None
    serial_list_ports = None

GAME_DIR = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
DATA_DIR = Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parent
WAVEFORMS_PATH = GAME_DIR / "reference_waveforms.json"
LEADERBOARD_PATH = DATA_DIR / "leaderboard.json"


def get_local_ip() -> str:
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return "127.0.0.1"


def parse_imu_csv(line: str) -> tuple[float, float] | None:
    """Parse CSV line from ESP32 collector into (gyro_svm_dps, acc_dyn_g)."""
    parts = [p.strip() for p in line.strip().split(",")]
    if len(parts) < 6:
        return None
    try:
        vals = [float(p) for p in parts[:8]]
    except ValueError:
        return None
    # Detect format:
    # A) timestamp_ms, ax, ay, az, acc_mag, gx, gy, gz ... (wifi_collector / usb_collector 14 cols)
    # B) timestamp_ms, ax, ay, az, gx, gy, gz (7+ cols)
    # C) ax, ay, az, gx, gy, gz (6 cols)
    if len(parts) >= 10:
        ax, ay, az = vals[1], vals[2], vals[3]
        gx, gy, gz = vals[5], vals[6], vals[7]
    elif len(parts) >= 7:
        ax, ay, az = vals[1], vals[2], vals[3]
        gx, gy, gz = vals[4], vals[5], vals[6]
    else:
        ax, ay, az = vals[0], vals[1], vals[2]
        gx, gy, gz = vals[3], vals[4], vals[5]
    acc_svm = math.sqrt(ax * ax + ay * ay + az * az)
    acc_dyn = abs(acc_svm - 1.0)
    gyro_svm = math.sqrt(gx * gx + gy * gy + gz * gz)
    return (round(gyro_svm, 2), round(acc_dyn, 3))


class SensorHub:
    """Manages active IMU stream (USB / Wi-Fi / Phone / Sim) and fans out to SSE clients."""

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.mode: str = "phone"  # default ready for phone/sim
        self.connected: bool = False
        self.status_msg: str = "Siap — pilih sumber sensor (Gelang USB/Wi-Fi, HP, atau Simulasi)"
        self.last_sample_ts: float = 0.0
        self.latest_gyro: float = 0.0
        self.latest_acc: float = 0.0
        self.stop_event = threading.Event()
        self.worker: threading.Thread | None = None
        self.subscribers: list[queue.Queue[dict[str, Any]]] = []

    def subscribe(self) -> queue.Queue[dict[str, Any]]:
        q: queue.Queue[dict[str, Any]] = queue.Queue(maxsize=64)
        with self.lock:
            self.subscribers.append(q)
        return q

    def unsubscribe(self, q: queue.Queue[dict[str, Any]]) -> None:
        with self.lock:
            if q in self.subscribers:
                self.subscribers.remove(q)

    def publish(self, gyro: float, acc: float, source: str) -> None:
        now = time.time()
        payload = {
            "t": round(now, 3),
            "gyro": round(max(0.0, float(gyro)), 2),
            "acc": round(max(0.0, float(acc)), 3),
            "source": source,
        }
        with self.lock:
            self.latest_gyro = payload["gyro"]
            self.latest_acc = payload["acc"]
            self.last_sample_ts = now
            self.connected = True
            dead: list[queue.Queue[dict[str, Any]]] = []
            for q in self.subscribers:
                try:
                    q.put_nowait(payload)
                except queue.Full:
                    try:
                        q.get_nowait()
                        q.put_nowait(payload)
                    except Exception:
                        dead.append(q)
            for d in dead:
                if d in self.subscribers:
                    self.subscribers.remove(d)

    def stop_worker(self) -> None:
        self.stop_event.set()
        if self.worker and self.worker.is_alive():
            self.worker.join(timeout=1.5)
        self.worker = None
        self.stop_event.clear()

    def connect(self, mode: str, port: str = "", baud: int = 115200, host: str = "192.168.4.1", tcp_port: int = 5000) -> dict[str, Any]:
        self.stop_worker()
        with self.lock:
            self.mode = mode
            self.connected = False

        if mode == "phone":
            with self.lock:
                self.status_msg = "Mode HP Aktif — buka halaman /phone di HP untuk mulai streaming"
            return self.get_status()

        if mode == "sim":
            with self.lock:
                self.connected = True
                self.status_msg = "Mode Simulasi Aktif (gerakkan mouse/slider atau tekan tombol uji)"
            return self.get_status()

        if mode == "usb":
            if serial is None:
                with self.lock:
                    self.status_msg = "pyserial belum terpasang di environment Python"
                return self.get_status()
            if not port:
                ports = list_serial_ports()
                if not ports:
                    with self.lock:
                        self.status_msg = "Tidak ada port USB ESP32 terdeteksi"
                    return self.get_status()
                port = ports[0]["device"]
            self.worker = threading.Thread(target=self._usb_loop, args=(port, baud), daemon=True)
            self.worker.start()
            with self.lock:
                self.status_msg = f"Menghubungkan Gelang via USB ({port} @ {baud})..."
            return self.get_status()

        if mode == "wifi":
            self.worker = threading.Thread(target=self._wifi_loop, args=(host, tcp_port), daemon=True)
            self.worker.start()
            with self.lock:
                self.status_msg = f"Menghubungkan Gelang via Wi-Fi TCP ({host}:{tcp_port})..."
            return self.get_status()

        return self.get_status()

    def _usb_loop(self, port: str, baud: int) -> None:
        ser = None
        last_emit = 0.0
        try:
            ser = serial.Serial(port, baud, timeout=0.2)
            with self.lock:
                self.connected = True
                self.status_msg = f"Terhubung: Gelang USB ({port})"
            while not self.stop_event.is_set():
                raw = ser.readline()
                if not raw:
                    continue
                parsed = parse_imu_csv(raw.decode("utf-8", errors="ignore"))
                if parsed:
                    now = time.time()
                    if now - last_emit >= 0.045:  # ~22 Hz smooth UI
                        self.publish(parsed[0], parsed[1], f"USB:{port}")
                        last_emit = now
        except Exception as exc:
            with self.lock:
                self.connected = False
                self.status_msg = f"USB terputus ({port}): {exc}"
        finally:
            if ser is not None:
                try:
                    ser.close()
                except Exception:
                    pass

    def _wifi_loop(self, host: str, tcp_port: int) -> None:
        sock = None
        last_emit = 0.0
        try:
            sock = socket.create_connection((host, tcp_port), timeout=4.0)
            sock.settimeout(0.5)
            buf = ""
            with self.lock:
                self.connected = True
                self.status_msg = f"Terhubung: Gelang Wi-Fi ({host}:{tcp_port})"
            while not self.stop_event.is_set():
                try:
                    chunk = sock.recv(1024)
                    if not chunk:
                        break
                    buf += chunk.decode("utf-8", errors="ignore")
                    while "\n" in buf:
                        line, buf = buf.split("\n", 1)
                        parsed = parse_imu_csv(line)
                        if parsed:
                            now = time.time()
                            if now - last_emit >= 0.045:
                                self.publish(parsed[0], parsed[1], f"WiFi:{host}")
                                last_emit = now
                except socket.timeout:
                    continue
        except Exception as exc:
            with self.lock:
                self.connected = False
                self.status_msg = f"Wi-Fi gagal ({host}:{tcp_port}): {exc}"
        finally:
            if sock is not None:
                try:
                    sock.close()
                except Exception:
                    pass

    def get_status(self) -> dict[str, Any]:
        with self.lock:
            alive = self.connected and (self.mode == "sim" or (time.time() - self.last_sample_ts) < 3.0)
            return {
                "mode": self.mode,
                "connected": alive,
                "status_msg": self.status_msg,
                "latest_gyro": self.latest_gyro,
                "latest_acc": self.latest_acc,
            }


def list_serial_ports() -> list[dict[str, str]]:
    if serial_list_ports is None:
        return []
    return [{"device": p.device, "description": p.description} for p in serial_list_ports.comports()]


def load_leaderboard() -> list[dict[str, Any]]:
    if not LEADERBOARD_PATH.exists():
        return []
    try:
        data = json.loads(LEADERBOARD_PATH.read_text(encoding="utf-8"))
        return sorted(data, key=lambda x: (-int(x.get("score", 0)), float(x.get("timestamp", 0))))
    except Exception:
        return []


def save_leaderboard(entries: list[dict[str, Any]]) -> None:
    tmp = LEADERBOARD_PATH.with_suffix(".tmp")
    tmp.write_text(json.dumps(entries, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(LEADERBOARD_PATH)


HUB = SensorHub()
LB_LOCK = threading.Lock()
HTTPS_PORT = 8443
HTTPS_ENABLED = False


class GameHandler(BaseHTTPRequestHandler):
    def log_message(self, fmt: str, *args: Any) -> None:
        return  # keep console clean

    def _send_json(self, obj: Any, status: int = 200) -> None:
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _send_file(self, path: Path, content_type: str) -> None:
        if not path.exists():
            self.send_error(HTTPStatus.NOT_FOUND, "File not found")
            return
        body = path.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _read_json_body(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length", "0"))
        if length <= 0:
            return {}
        raw = self.rfile.read(length)
        return json.loads(raw.decode("utf-8"))

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        p = parsed.path

        if p in ("/", "/index.html"):
            return self._send_file(GAME_DIR / "index.html", "text/html; charset=utf-8")
        if p in ("/phone", "/phone.html"):
            return self._send_file(GAME_DIR / "phone.html", "text/html; charset=utf-8")
        if p == "/bg_world.jpg":
            return self._send_file(GAME_DIR / "bg_world.jpg", "image/jpeg")
        if p == "/logo_title.png":
            return self._send_file(GAME_DIR / "logo_title.png", "image/png")
        if p in ("/btn_sand.png", "/btn_crimson.png", "/btn_moss.png", "/card_tablet.png", "/arena_hud.png", "/arena_board.png"):
            return self._send_file(GAME_DIR / p.lstrip("/"), "image/png")
        if p == "/bgm.mp3":
            return self._send_file(GAME_DIR / "bgm.mp3", "audio/mpeg")
        if p == "/belajar_lagi.mp3":
            return self._send_file(GAME_DIR / "belajar_lagi.mp3", "audio/mpeg")
        if p == "/api/waveforms":
            return self._send_file(WAVEFORMS_PATH, "application/json; charset=utf-8")
        if p == "/api/ports":
            return self._send_json({"ports": list_serial_ports()})
        if p == "/api/status":
            st = HUB.get_status()
            st["local_ip"] = get_local_ip()
            st["port"] = self.server.server_port
            st["https_port"] = HTTPS_PORT if HTTPS_ENABLED else None
            return self._send_json(st)
        if p == "/api/leaderboard":
            with LB_LOCK:
                return self._send_json({"entries": load_leaderboard()[:20]})
        if p == "/api/stream":
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Connection", "keep-alive")
            self.end_headers()
            q = HUB.subscribe()
            try:
                while True:
                    try:
                        item = q.get(timeout=1.0)
                        msg = f"data: {json.dumps(item)}\n\n".encode("utf-8")
                        self.wfile.write(msg)
                        self.wfile.flush()
                    except queue.Empty:
                        self.wfile.write(b": keepalive\n\n")
                        self.wfile.flush()
            except Exception:
                pass
            finally:
                HUB.unsubscribe(q)
            return

        self.send_error(HTTPStatus.NOT_FOUND)

    def do_POST(self) -> None:
        p = urlparse(self.path).path
        data = self._read_json_body()

        if p == "/api/connect":
            res = HUB.connect(
                mode=str(data.get("mode", "phone")),
                port=str(data.get("port", "")),
                baud=int(data.get("baud", 115200)),
                host=str(data.get("host", "192.168.4.1")),
                tcp_port=int(data.get("tcp_port", 5000)),
            )
            return self._send_json(res)

        if p == "/api/phone_sample":
            gyro = float(data.get("gyro", 0.0))
            acc = float(data.get("acc", 0.0))
            HUB.publish(gyro, acc, "Phone")
            return self._send_json({"ok": True})

        if p == "/api/leaderboard":
            name = str(data.get("name", "Peserta")).strip()[:30] or "Peserta"
            org = str(data.get("org", "")).strip()[:30]
            score = max(0, min(3000, int(data.get("score", 0))))
            avg_sim = round(float(data.get("avg_similarity", 0.0)), 1)
            grade = str(data.get("grade", "B"))[:3]
            source = str(data.get("source", "HelpBand"))[:20]
            entry = {
                "id": int(time.time() * 1000),
                "name": name,
                "org": org,
                "score": score,
                "avg_similarity": avg_sim,
                "grade": grade,
                "source": source,
                "timestamp": time.time(),
            }
            with LB_LOCK:
                entries = load_leaderboard()
                entries.append(entry)
                entries = sorted(entries, key=lambda x: (-int(x.get("score", 0)), float(x.get("timestamp", 0))))[:50]
                save_leaderboard(entries)
            return self._send_json({"ok": True, "entry": entry, "entries": entries[:20]})

        self.send_error(HTTPStatus.NOT_FOUND)

    def do_DELETE(self) -> None:
        p = urlparse(self.path).path
        if p == "/api/leaderboard":
            with LB_LOCK:
                save_leaderboard([])
            return self._send_json({"ok": True, "entries": []})
        self.send_error(HTTPStatus.NOT_FOUND)


def main() -> None:
    global HTTPS_PORT, HTTPS_ENABLED
    parser = argparse.ArgumentParser(description="HelpBand Signal Match — Booth Game Server")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--https-port", type=int, default=8443)
    parser.add_argument("--browser", action="store_true", help="Buka di browser alih-alih jendela desktop")
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()
    HTTPS_PORT = args.https_port

    ip = get_local_ip()
    srv = ThreadingHTTPServer(("0.0.0.0", args.port), GameHandler)

    # Start HTTPS server for real phone Gyroscope & Accelerometer (Secure Context required by mobile browsers)
    https_srv = None
    cert_file = DATA_DIR / "cert.pem"
    key_file = DATA_DIR / "key.pem"
    if not (cert_file.exists() and key_file.exists()):
        cert_file = GAME_DIR / "cert.pem"
        key_file = GAME_DIR / "key.pem"
    if cert_file.exists() and key_file.exists():
        try:
            ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            ctx.load_cert_chain(certfile=str(cert_file), keyfile=str(key_file))
            https_srv = ThreadingHTTPServer(("0.0.0.0", args.https_port), GameHandler)
            https_srv.socket = ctx.wrap_socket(https_srv.socket, server_side=True)
            threading.Thread(target=https_srv.serve_forever, daemon=True).start()
            HTTPS_ENABLED = True
        except Exception as exc:
            print(f"[WARN] HTTPS gagal start: {exc}")

    print(f"============================================================")
    print(f"  HelpBand Signal Match — Booth Exhibition Game Server")
    print(f"  Layar Booth (Laptop) : http://localhost:{args.port}/")
    if HTTPS_ENABLED:
        print(f"  Gyro HP (HTTPS Wajib): https://{ip}:{args.https_port}/phone")
        print(f"    (Di HP klik Lanjutkan/Advanced -> Proceed jika ada warning cert)")
    else:
        print(f"  Controller HP        : http://{ip}:{args.port}/phone")
    print(f"============================================================")
    webview_mod = None
    if not args.no_browser and not args.browser:
        try:
            import webview as webview_mod  # type: ignore[no-redef]
        except Exception:
            webview_mod = None

    try:
        if webview_mod is not None:
            threading.Thread(target=srv.serve_forever, daemon=True).start()
            webview_mod.create_window(
                "HelpBand Signal Match",
                f"http://127.0.0.1:{args.port}/",
                width=1366,
                height=820,
                min_size=(1024, 680),
            )
            webview_mod.start()
        else:
            if not args.no_browser:
                threading.Timer(0.8, lambda: webbrowser.open(f"http://localhost:{args.port}/")).start()
            srv.serve_forever()
    except KeyboardInterrupt:
        print("\nServer dihentikan.")
    finally:
        HUB.stop_worker()
        srv.server_close()
        if https_srv is not None:
            https_srv.server_close()


if __name__ == "__main__":
    main()
