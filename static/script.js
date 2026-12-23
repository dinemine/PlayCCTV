// =====================================================
// CCTV + CUACA BMKG
// Satu siklus mengikuti CCTV yang benar-benar sedang
// diputar VLC. Jika watchdog/VLC melewati CCTV mati,
// halaman otomatis mengikuti CCTV berikutnya.
// =====================================================



const weatherWidget = document.getElementById("weather-widget");
const cctvNameEl = document.getElementById("cctv-name");
const cctvStateEl = document.getElementById("cctv-state");
const syncEl = document.getElementById("sync-status");

let currentAlias = "";
let currentCameraId = null;
let lastState = "";
let lastTime = 0;
let weatherRequestId = 0;
let lastWeatherAlias = "";


function getWeatherIcon(weatherCode) {
    const code = Number(weatherCode);
    switch (code) {
        case 0: return "☀️";
        case 1:
        case 2: return "🌤️";
        case 3: return "☁️";
        case 4:
        case 5: return "🌫️";
        case 10:
        case 60:
        case 61:
        case 63:
        case 80:
        case 81:
        case 95:
        case 97: return "🌧️";
        case 100:
        case 101:
        case 102: return "🌤️";
        default: return "🌤️";
    }
}


function showLoading(message = "Memuat data cuaca...") {
    weatherWidget.innerHTML = `
        <div class="loading">${message}</div>
    `;
}

async function fetchWeather(adm4, alias) {
    const requestId = ++weatherRequestId;

    try {
        showLoading(`Memuat cuaca ${alias}...`);

        const url =
            `https://api.bmkg.go.id/publik/prakiraan-cuaca?adm4=${encodeURIComponent(adm4)}`;

        const response = await fetch(url, {
            cache: "no-store"
        });

        if (!response.ok) {
            throw new Error(`HTTP ${response.status}`);
        }

        const data = await response.json();

        if (!data.data || !data.data.length) {
            throw new Error("Data BMKG tidak ditemukan");
        }

        const lokasi = data.data[0].lokasi;
        const cuaca = data.data[0].cuaca;

        if (!cuaca || !cuaca.length || !cuaca[0] || !cuaca[0].length) {
            throw new Error("Prakiraan cuaca BMKG kosong");
        }

        const currentWeather = cuaca[0][0];

        const temperature = currentWeather.t;
        const humidity = currentWeather.hu;
        const wind = currentWeather.ws;
        const description = currentWeather.weather_desc;
        const icon = getWeatherIcon(currentWeather.weather);

        // Jangan menimpa tampilan jika CCTV sudah berganti
        // saat request BMKG masih berjalan.
        if (
            requestId !== weatherRequestId ||
            alias !== currentAlias
        ) {
            return;
        }

        weatherWidget.innerHTML = `
            <div class="weather-content">

                <div class="wx-top">
                    <div class="wx-temp-row">
                        <span class="wx-temp">${temperature}&deg;</span>
                        <span class="weather-icon">${icon}</span>
                    </div>

                    <div class="wx-city">${alias}</div>
                </div>

                <div class="wx-condition">
                    <span class="wx-cond-icon">${icon}</span>
                    <span class="wx-cond-text">${description}</span>
                </div>

                <div class="wx-details">

                    <div class="wx-detail-item">
                        <span class="wx-detail-label">Angin</span>
                        <span class="wx-detail-val">
                            ${wind} km/jam
                        </span>
                    </div>

                    <div class="wx-detail-item">
                        <span class="wx-detail-label">Kelembapan</span>
                        <span class="wx-detail-val">
                            ${humidity}%
                        </span>
                    </div>

                </div>

            </div>
        `;

        console.log("BMKG:", alias, adm4, lokasi);

    } catch (error) {

        if (requestId !== weatherRequestId) {
            return;
        }

        console.error(`Gagal BMKG ${alias}:`, error);

        weatherWidget.innerHTML = `
            <div class="error">
                <div class="error-title">
                    Data cuaca gagal dimuat
                </div>

                <div class="error-location">
                    ${alias}
                </div>

                <div class="error-message">
                    ADM4 BMKG: ${adm4}
                </div>
            </div>
        `;
    }
}


function showUnknownCamera(alias) {
    weatherWidget.innerHTML = `
        <div class="error">
            <div class="error-title">Lokasi BMKG belum tersedia</div>
            <div class="error-location">${alias || "Unknown"}</div>
            <div class="error-message">
                Alias CCTV belum mempunyai pasangan ADM4 di script.js.
            </div>
        </div>
    `;
}


async function syncWithVlc() {
    try {

        const response = await fetch(
            `/now?t=${Date.now()}`,
            {
                cache: "no-store"
            }
        );

        const data = await response.json();

        const alias = (
            data.alias_name ||
            data.title ||
            ""
        ).trim();

        const adm4 = String(
            data.adm4 || ""
        ).trim();

        const state = (
            data.state ||
            "unknown"
        ).toLowerCase();

        const time = Number(data.time || 0);

        const isDead =
            state === "stopped" ||
            state === "ended" ||
            state === "error" ||
            (
                state === "playing" &&
                time <= 0
            );

        const itemId = data.current_item_id;

        cctvNameEl.textContent =
            isDead ? "Loading..." : (alias || "Loading...");

        cctvStateEl.textContent = state;

        cctvStateEl.className =
            `cctv-state state-${state}`;

        syncEl.textContent =
            `VLC: ${state}`;


        // ==========================================
        // VLC OFFLINE
        // ==========================================

        if (
            !alias ||
            alias === "Loading..." ||
            state === "offline" ||
            isDead
        ) {

            if (currentAlias !== "Loading...") {

                currentAlias = "Loading...";

                weatherRequestId++;

                showLoading(
                    "Menunggu koneksi VLC..."
                );
            }

            return;
        }


        // ==========================================
        // CEK APAKAH CCTV BERUBAH
        // ==========================================

        const cameraChanged =
            itemId !== currentCameraId ||
            alias !== currentAlias;


        if (cameraChanged) {

            currentCameraId = itemId;

            currentAlias = alias;


            // ======================================
            // ADM4 DIAMBIL LANGSUNG DARI /now
            // ======================================

            if (!adm4) {

                weatherRequestId++;

                weatherWidget.innerHTML = `
                    <div class="error">

                        <div class="error-title">
                            ADM4 belum tersedia
                        </div>

                        <div class="error-location">
                            ${alias}
                        </div>

                        <div class="error-message">
                            ADM4 kamera belum diisi
                            pada config.json
                        </div>

                    </div>
                `;

            } else {

                lastWeatherAlias = alias;

                fetchWeather(
                    adm4,
                    alias
                );
            }
        }


        lastState = state;

        lastTime =
            Number(data.time || 0);

    } catch (error) {

        console.error(
            "Gagal sinkronisasi VLC:",
            error
        );

        syncEl.textContent =
            "VLC: tidak terhubung";

        cctvStateEl.textContent =
            "offline";

        cctvStateEl.className =
            "cctv-state state-offline";
    }
}

// Sinkron cepat supaya perpindahan CCTV dari watchdog/VLC
// segera tercermin di halaman.
syncWithVlc();
setInterval(syncWithVlc, 2000);
