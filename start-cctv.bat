@echo off
setlocal
cd /d "%~dp0"

echo ==========================================
echo       CCTV + CUACA - 2 BROWSER
echo ==========================================

where python >nul 2>nul
if errorlevel 1 (
    echo [ERROR] Python tidak ditemukan di PATH.
    pause
    exit /b 1
)

if not exist "requirements.txt" (
    echo [ERROR] requirements.txt tidak ditemukan.
    pause
    exit /b 1
)

set "VLC_PATH=C:\Program Files\VideoLAN\VLC\vlc.exe"
if not exist "%VLC_PATH%" set "VLC_PATH=C:\Program Files (x86)\VideoLAN\VLC\vlc.exe"
if not exist "%VLC_PATH%" (
    echo [ERROR] VLC tidak ditemukan.
    pause
    exit /b 1
)

if not exist "cctvRegular.xspf" (
    echo [ERROR] cctvRegular.xspf tidak ditemukan.
    pause
    exit /b 1
)

if not exist "templates\index.html" (
    echo [ERROR] templates\index.html tidak ditemukan.
    pause
    exit /b 1
)

if not exist "templates\cuaca.html" (
    echo [ERROR] templates\cuaca.html tidak ditemukan.
    pause
    exit /b 1
)

echo [1/5] Mengecek dependencies...
python -m pip install -r requirements.txt
if errorlevel 1 (
    echo [ERROR] Gagal install dependencies.
    pause
    exit /b 1
)

echo [2/5] Membersihkan proses lama...
taskkill /F /IM vlc.exe >nul 2>nul
taskkill /F /IM pythonw.exe >nul 2>nul
timeout /t 1 /nobreak >nul

echo [3/5] Menjalankan VLC CCTV...
start "VLC - CCTV" "%VLC_PATH%" --no-one-instance --http-port=8080 --http-password=jitv2026 --playlist-autostart "%~dp0cctvRegular.xspf" --fullscreen --qt-fullscreen-screennumber=1 --loop --video-on-top --no-video-title-show --no-osd --quiet --network-caching=2000 --rtsp-caching=2000 --http-reconnect
timeout /t 4 /nobreak >nul

echo [4/5] Menjalankan app.py dan watchdog...
start "Flask - CCTV" pythonw "%~dp0app.py"
start "Watchdog - CCTV" pythonw "%~dp0watchdog.py"
timeout /t 3 /nobreak >nul

echo [5/5] Browser tidak dibuka otomatis.

echo.
echo ==========================================
echo SISTEM BERJALAN
echo ==========================================
echo CCTV   : http://127.0.0.1:5055/cctv
echo Cuaca  : http://127.0.0.1:5055/cuaca
echo VLC    : http://127.0.0.1:8080
echo.
echo Browser dapat dibuka manual kapan saja dengan mengetik alamat di atas.
echo Cuaca tetap mengikuti CCTV aktif dari /now.
echo ==========================================

endlocal