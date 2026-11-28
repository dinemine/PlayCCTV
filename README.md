CTV + Cuaca BMKG — 2 Browser Sinkron

Project ini memisahkan output menjadi dua halaman browser, tetapi keduanya membaca sumber CCTV VLC yang sama.

## Browser 1 — Alias CCTV

```text
http://localhost:5055/cctv
```

Menampilkan alias CCTV yang sedang aktif dari `app.py`.

## Browser 2 — Cuaca BMKG

```text
http://localhost:5055/cuaca
```

Menampilkan cuaca berdasarkan alias CCTV yang sedang aktif.

**Cuaca tidak memakai timer untuk berpindah lokasi.** Halaman cuaca mengecek `/now` setiap 2 detik. Jika `current_item_id` VLC berubah karena CCTV selesai, gagal, atau watchdog melakukan `pl_next`, halaman cuaca ikut berpindah.

## Alur

```text
VLC Playlist
    |
    v
app.py /now
    |
    +--------------------+
    |                    |
    v                    v
Browser 1            Browser 2
Alias CCTV           Cuaca BMKG
    |                    |
    +---------+----------+
              |
        CCTV mati/stuck
              |
          watchdog.py
              |
           pl_next
              |
              v
        CCTV berikutnya
              |
       alias + cuaca ikut
          berubah
```

## Menjalankan

1. Pastikan IP VLC_HOST yang berada di .env, watchdog.py diubah menyesuaikan IP adrress PC
2. Pastikan VLC Web Interface aktif dan password sama dengan `.env`.
3. Pastikan Python tersedia.
4. Double-click `start-cctv.bat`.
5. Script menjalankan VLC, `app.py`, `watchdog.py`, lalu membuka dua browser.

VLC Web Interface diperlukan karena `app.py` dan watchdog membaca status VLC melalui endpoint HTTP. Konfigurasi dasar tersebut mengikuti project CCTV sebelumnya.

## Konfigurasi `.env`

```text
VLC_PASSWORD=jitv2026
VLC_HOST=http://localhost:8080
PORT=5055
DAFTAR_KAMERA_URL=http://10.200.253.2:8040/daftar_kamera #(sewaktu-waktu berubah jika IP dashboard cctv daftar_kamera berubah, menyesuaikan IP dashboard monitoring CCTV)

WATCHDOG_VLC_HOST=http://localhost:8080
WATCHDOG_VLC_PORT=

TELEGRAM_ENABLED=false
TELEGRAM_BOT_TOKEN=
TELEGRAM_CHAT_ID=
```
VLC_HOST localhost mengikuti IP address PC
Jika ingin menggunakan host + port terpisah untuk watchdog, boleh gunakan:

```text
WATCHDOG_VLC_HOST=http://localhost
WATCHDOG_VLC_PORT=8080
```

## Menambahkan lokasi BMKG

Edit:

```text
static/weather.js
```

Tambahkan pasangan:

```javascript
{ name: 'Alias CCTV', adm4: 'kode ADM4 BMKG' }
```

## kode ADM4

```kode ADM4
diambil dari website BMKG, sebelum mencari ADM4, mencari lokasi CCTV berada di kabupaten,kecamatan mana, 
setelah itu mencari kode ADM4 di website BMKG
```

```daftar_kamera
jika terdapat error di alias_name dan cuaca pastikan di dashboard monitoring cctv URL rtmp sama semua, jika URL lokal maka seluruh CCTV menggunakan IP lokal, jika IP Public menggunakan IP Public semua
```

Nama `name` harus sama dengan `alias_name` CCTV agar dapat dipasangkan otomatis.
# PlayCCTV-
Sistem monitoring CCTV berbasis Python dan Flask yang terintegrasi dengan VLC dan API BMKG. Menampilkan alias kamera aktif serta informasi cuaca secara sinkron pada dua halaman browser. Dilengkapi watchdog untuk mendeteksi stream bermasalah, melewati kamera gagal, mengelola playlist, dan mengirim notifikasi gangguan melalui Telegram.

