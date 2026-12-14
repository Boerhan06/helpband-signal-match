<div align="center">

<img src="logo_title.png" alt="HelpBand Signal Match" width="420" />

**Tiru pola sinyal sensor gerak asli secara *real-time*—pakai gelang HelpBand, gyro HP, atau simulasi.**

<p>
  <img src="https://img.shields.io/badge/Python-3.10%2B-3776AB?style=flat-square&logo=python&logoColor=white" alt="Python 3.10+" />
  <img src="https://img.shields.io/badge/Input-ESP32--S3%20%7C%20Gyro%20HP-E7352C?style=flat-square" alt="ESP32-S3 or Phone Gyro" />
  <img src="https://img.shields.io/badge/Stream-SSE%2020%20Hz-16A34A?style=flat-square" alt="SSE 20 Hz" />
  <img src="https://img.shields.io/badge/Frontend-Zero%20Build%20HTML%2FJS-F59E0B?style=flat-square" alt="Zero Build" />
</p>

[Cara Main](#cara-main) ·
[Mode Input](#mode-input) ·
[Quick Start](#quick-start) ·
[Gyro HP (HTTPS)](#mengaktifkan-gyro-hp-https) ·
[Endpoint API](#endpoint-api)

</div>

---

**HelpBand Signal Match** adalah game interaktif pameran untuk proyek **HelpBand (Smart SOS Gesture Wristband)**. Alih-alih sekadar melihat demo alat, pengunjung bisa langsung mencoba meniru pola *gyroscope* (`|ω|`) dan *accelerometer* (`|a|`) dari dataset asli—mulai dari gestur darurat *Triple Wrist Twist* sampai aktivitas harian seperti tepuk tangan atau melambai.

Semua berjalan lokal lewat satu server Python ringan tanpa proses *build* frontend.

---

## Cara Main

1. **Baca Grafik Target** — Panel atas menampilkan bentuk gelombang rujukan berdurasi 5 detik dari rekaman sensor asli.
2. **Gerakkan Tangan** — Panel bawah menggambar sinyal gerakanmu secara langsung (20 Hz). Ikuti ritme dan puncak gelombangnya semirip mungkin.
3. **Kumpulkan Poin & Masuk Papan Juara** — Kemiripan dinilai dari korelasi bentuk sinyal dan intensitas gerak, lalu dikonversi ke **Grade `S / A / B / C`**.

| Mode | Format | Keterangan |
| :--- | :--- | :--- |
| **Arcade** | 3 Ronde acak (maks. `3.000` poin) | Skor otomatis masuk ke papan **Top Juara** (`leaderboard.json`) |
| **Latihan** | Bebas pilih gerakan | Cocok untuk pemanasan sebelum mengejar skor |

**8 Variasi Gerakan:** *Triple Wrist Twist (SOS)*, *Tepuk Tangan*, *Melambai*, *Berjalan*, *Makan*, *Menulis*, *Mengetik*, dan *Diam*.

---

## Mode Input

Server mendukung 4 sumber data dan bisa diganti kapan saja langsung dari layar booth:

| Sumber | Koneksi | Catatan |
| :--- | :--- | :--- |
| **Gelang HelpBand (USB)** | Serial COM (`115200` baud) | Streaming 50 Hz, butuh `pyserial` |
| **Gelang HelpBand (Wi-Fi)** | TCP `192.168.4.1:5000` | Tanpa kabel saat pameran |
| **Gyro HP** | `https://<IP-Laptop>:8443/phone` | Pakai sensor gerak HP lewat *DeviceMotion API* |
| **Mode Simulasi** | Langsung di browser laptop | Untuk uji cepat tanpa hardware tambahan |

```mermaid
flowchart LR
    A["Gelang ESP32-S3\n(USB / Wi-Fi)"] --> D["server.py\nSensorHub"]
    B["Gyro HP\n(/phone via HTTPS)"] --> D
    C["Mode Simulasi"] --> D
    D -- "SSE /api/stream" --> E["Layar Booth\n(index.html)"]
    E -- "POST /api/leaderboard" --> F["leaderboard.json"]
```

---

## Quick Start

Pastikan **Python 3.10+** sudah terpasang.

```powershell
# 1. Clone repo
git clone https://github.com/Boerhan06/helpband-signal-match.git
cd helpband-signal-match

# 2. Install dependensi (hanya pyserial untuk mode Gelang USB)
pip install -r requirements.txt

# 3. Jalankan server game
python server.py
```

Browser akan terbuka otomatis ke `http://localhost:8765/`.

### Opsi CLI

```powershell
python server.py --port 8765 --https-port 8443 --no-browser
```

| Flag | Default | Fungsi |
| :--- | :---: | :--- |
| `--port` | `8765` | Port HTTP untuk layar booth di laptop |
| `--https-port` | `8443` | Port HTTPS khusus controller Gyro HP |
| `--no-browser` | `false` | Jalankan server tanpa membuka tab browser otomatis |

---

## Mengaktifkan Gyro HP (HTTPS)

Browser modern di Android dan iOS hanya mengizinkan akses *Gyroscope* & *Accelerometer* pada koneksi **HTTPS**. Buat sertifikat lokal sekali saja di folder proyek:

```powershell
openssl req -x509 -newkey rsa:2048 -keyout key.pem -out cert.pem -days 365 -nodes -subj "/CN=helpband-booth"
```

Setelah `cert.pem` dan `key.pem` ada di folder proyek:

1. Jalankan ulang `python server.py`.
2. Pastikan HP dan laptop berada di jaringan Wi-Fi/Hotspot yang sama.
3. Buka `https://<IP-Laptop>:8443/phone` di browser HP (pilih **Advanced → Proceed** saat peringatan sertifikat lokal muncul).
4. Ketuk tombol **Aktifkan Sensor**, lalu goyangkan HP untuk mulai bermain.

> `cert.pem`, `key.pem`, dan `leaderboard.json` sudah masuk `.gitignore` agar kredensial lokal serta skor pameran tidak ikut ter-commit.

---

## Endpoint API

| Method & Path | Fungsi |
| :--- | :--- |
| `GET /` | Layar utama booth game (`index.html`) |
| `GET /phone` | Halaman controller Gyro HP (`phone.html`) |
| `GET /api/stream` | *Server-Sent Events* (SSE) aliran sinyal `{gyro, acc, source}` |
| `GET /api/waveforms` | Daftar 8 pola sinyal rujukan (`reference_waveforms.json`) |
| `POST /api/connect` | Ganti sumber sensor (`usb`, `wifi`, `phone`, `sim`) |
| `POST /api/phone_sample` | Terima sampel gerak real-time dari halaman `/phone` |
| `GET / POST / DELETE /api/leaderboard` | Ambil, simpan, atau reset papan skor lokal |

---

## Struktur Berkas

```text
helpband-signal-match/
├── server.py                 # Server HTTP/HTTPS, bridge Serial/TCP, & SSE hub
├── index.html                # UI utama layar booth (2 grafik live + leaderboard)
├── phone.html                # Controller Gyro HP berbasis DeviceMotion API
├── reference_waveforms.json  # 8 pola sinyal IMU rujukan dari dataset HelpBand
├── bgm.mp3                   # Musik latar arena
├── bg_world.jpg, logo_title.png, btn_*.png, card_tablet.png, arena_*.png
└── requirements.txt          # Dependensi Python (pyserial)
```

---

<div align="center">
  <sub>Bagian dari proyek pameran <strong>HelpBand</strong> — Kelompok 2</sub>
</div>
