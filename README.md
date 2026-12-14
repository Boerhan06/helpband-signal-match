# HelpBand Signal Match

Game interaktif pameran untuk proyek **HelpBand (Smart SOS Gesture Wristband)**. Peserta meniru 8 pola sinyal IMU asli (Gyroscope `|ω|` & Accelerometer `|a|`) secara *real-time* menggunakan gelang **ESP32-S3** (USB/Wi-Fi), **Gyro HP** (via HTTPS), atau **Mode Simulasi**.

## Cara Menjalankan

`powershell
# 1. Install dependency (untuk mode Gelang USB)
pip install -r requirements.txt

# 2. Jalankan server game
python server.py
`

- Layar Booth (Laptop): `http://localhost:8765/`
- Controller Gyro HP (opsional, buat sertifikat SSL lokal dulu jika perlu): `https://<IP-Laptop>:8443/phone`

## Fitur Utama
- **Dual Live Telemetry Charts:** Grafik Target (rujukan 5 detik) & Grafik Real-Time (20 Hz).
- **8 Variasi Gerakan:** *Triple Wrist Twist (SOS)*, *Tepuk Tangan*, *Melambai*, *Berjalan*, *Makan*, *Menulis*, *Mengetik*, dan *Diam*.
- **Mode Arcade (3 Ronde) & Mode Latihan:** Penilaian kemiripan pola (*cross-correlation* + energi), Grade `S/A/B/C`, efek suara, konfeti, dan Leaderboard JSON persisten.
