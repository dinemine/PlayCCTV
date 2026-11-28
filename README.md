# CCTV + Cuaca BMKG — 2 Browser Sinkron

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

1. Pastikan VLC Web Interface aktif dan password sama dengan `.env`.
2. Pastikan Python tersedia.
3. Double-click `start-cctv.bat`.
4. Script menjalankan VLC, `app.py`, `watchdog.py`, lalu membuka dua browser.

VLC Web Interface diperlukan karena `app.py` dan watchdog membaca status VLC melalui endpoint HTTP. Konfigurasi dasar tersebut mengikuti project CCTV sebelumnya.

## Konfigurasi `.env`

```text
VLC_PASSWORD=jitv2026
VLC_HOST=http://localhost:8080
PORT=5055
DAFTAR_KAMERA_URL=http://10.200.253.2:8040/daftar_kamera

WATCHDOG_VLC_HOST=http://localhost:8080
WATCHDOG_VLC_PORT=

TELEGRAM_ENABLED=false
TELEGRAM_BOT_TOKEN=
TELEGRAM_CHAT_ID=
```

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

Nama `name` harus sama dengan `alias_name` CCTV agar dapat dipasangkan otomatis.
