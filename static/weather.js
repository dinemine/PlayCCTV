// =====================================================
// CUACA BMKG - TERIKAT PADA CCTV VLC
// Tidak ada timer pergantian lokasi.
// Lokasi hanya berubah jika current_item_id / alias CCTV berubah.
// =====================================================


const widget = document.getElementById('weather-widget');
let currentCameraId = null;
let currentAlias = '';
let currentAdm4 = '';
let weatherRequestId = 0;
let weatherRefreshTimer = null;

function normalize(value) {
    return String(value || '').replace(/\s+/g, ' ').trim().toLowerCase();
}

function icon(code) {
    switch (Number(code)) {
        case 0: return '☀️';
        case 1:
        case 2: return '🌤️';
        case 3: return '☁️';
        case 4:
        case 5: return '🌫️';
        case 10:
        case 60:
        case 61:
        case 63:
        case 80:
        case 81:
        case 95:
        case 97: return '🌧️';
        case 100:
        case 101:
        case 102: return '🌤️';
        default: return '🌤️';
    }
}

function loading(text) {
    widget.innerHTML = `<div class="loading">${text}</div>`;
}

function parseBmkgLocalDate(dateStr) {
    if (!dateStr || typeof dateStr !== 'string') return null;
    const normalized = dateStr.includes('T') ? dateStr : dateStr.replace(' ', 'T');
    const parsed = new Date(normalized);
    return Number.isNaN(parsed.getTime()) ? null : parsed;
}

function pickClosestWeather(bmkgPayload, hourStart) {
    const days = bmkgPayload?.data;
    if (!Array.isArray(days) || days.length === 0) {
        return null;
    }

    const parsedHour = parseBmkgLocalDate(hourStart);
    const anchor = parsedHour || new Date();
    if (!parsedHour) {
        anchor.setMinutes(0, 0, 0);
    }

    let closestItem = null;
    let smallestDiff = Infinity;

    for (const day of days) {
        const blocks = day?.cuaca;
        if (!Array.isArray(blocks)) continue;

        for (const block of blocks) {
            if (!Array.isArray(block)) continue;

            for (const item of block) {
                const itemTime = parseBmkgLocalDate(item?.local_datetime);
                if (!itemTime) continue;

                const diff = Math.abs(itemTime.getTime() - anchor.getTime());
                if (diff < smallestDiff) {
                    smallestDiff = diff;
                    closestItem = item;
                }
            }
        }
    }

    return closestItem || days[0]?.cuaca?.[0]?.[0] || null;
}

function scheduleWeatherRefresh(nextUpdate, adm4) {
    clearTimeout(weatherRefreshTimer);

    const refreshAt = parseBmkgLocalDate(nextUpdate);
    if (!refreshAt) {
        return;
    }

    weatherRefreshTimer = setTimeout(() => {
        if (adm4 === currentAdm4 && currentAlias && currentAlias !== 'offline') {
            fetchWeather(adm4, currentAlias);
        }
    }, Math.max(0, refreshAt.getTime() - Date.now()));
}

async function fetchWeather(adm4, alias) {
    const requestId = ++weatherRequestId;
    const cleanAdm4 = (adm4 ?? '').toString().trim();

    loading(`Memuat cuaca ${alias}...`);

    try {
        if (!cleanAdm4) {
            if (requestId !== weatherRequestId || alias !== currentAlias) {
                return;
            }

            widget.innerHTML = `
                <div class="wx-empty">
                    <div class="wx-city">${alias}</div>
                    <small>ADM4 kamera belum diisi</small>
                </div>
            `;
            return;
        }

        const params = new URLSearchParams({
            adm4: cleanAdm4,
            alias: alias || ''
        });

        const response = await fetch(`/cuaca-data?${params.toString()}`, {
            cache: 'no-store'
        });

        if (!response.ok) {
            throw new Error(`HTTP ${response.status}`);
        }

        const payload = await response.json();

        if (
            requestId !== weatherRequestId ||
            cleanAdm4 !== currentAdm4
        ) {
            return;
        }

        scheduleWeatherRefresh(payload?.next_update, cleanAdm4);

        if (!payload?.status) {
            throw new Error(payload?.message || 'Gagal mengambil data cuaca dari server');
        }

        const w = pickClosestWeather(payload.data, payload.hour_start);

        if (!w) {
            throw new Error('Data BMKG kosong');
        }

        const weatherIcon = icon(w.weather);

        widget.innerHTML = `
            <div class="wx-top">
                <div class="wx-temp-row">
                    <span class="wx-temp">${w.t ?? '-'}&deg;</span>
                    <span class="weather-icon">${weatherIcon}</span>
                </div>

                <div class="wx-city">${currentAlias}</div>
            </div>

            <div class="wx-condition">
                ${weatherIcon}
                <span>${w.weather_desc || '-'}</span>
            </div>

            <div class="wx-details">
                <div>
                    <b>Angin</b>
                    <span>${w.ws ?? '-'} km/jam</span>
                </div>

                <div>
                    <b>Kelembapan</b>
                    <span>${w.hu ?? '-'}%</span>
                </div>
            </div>
        `;

    } catch (error) {
        if (requestId !== weatherRequestId || cleanAdm4 !== currentAdm4) {
            return;
        }

        widget.innerHTML = `
            <div class="error">
                <b>Data cuaca gagal dimuat</b>
                <div>${currentAlias}</div>
                <small>${error.message}</small>
            </div>
        `;
    }
}

async function syncWeatherToVlc() {
    if (isSyncingWeather) return;
    isSyncingWeather = true;

    try {
        const response = await fetch(`/now?t=${Date.now()}`, { cache: 'no-store' });
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
        const data = await response.json();
        const alias = String(data.alias_name || data.title || '').trim();
        const cameraName = String(data.camera_name || '').trim();
        const adm4 = String(data.adm4 || '').trim();
        const itemId = data.current_item_id;
        const state = String(data.state || '').toLowerCase();
        const time = Number(data.time || 0);
        const isDead =
            state === 'stopped' ||
            state === 'ended' ||
            state === 'error' ||
            (state === 'playing' && time <= 0);

        // Jangan ganti-ganti lokasi saat VLC offline.
        if (!alias || alias === 'Loading...' || state === 'offline' || isDead) {
            if (currentAlias !== 'offline') {
                currentAlias = 'offline';
                currentCameraId = null;
                currentAdm4 = '';
                weatherRequestId++;
                clearTimeout(weatherRefreshTimer);
                loading('Menunggu koneksi VLC...');
            }
            return;
        }

        // Satu-satunya pemicu perpindahan cuaca adalah CCTV VLC berubah.
        const changed = itemId !== currentCameraId || normalize(alias) !== normalize(currentAlias);
        const adm4Changed = adm4 !== currentAdm4;
        if (!changed && !adm4Changed) return;

        currentCameraId = itemId;
        currentAlias = alias;
        currentAdm4 = adm4;

        if (!adm4) {
            currentAdm4 = '';
            clearTimeout(weatherRefreshTimer);
            weatherRequestId++;

            widget.innerHTML = `
                <div class="error">
                    <b>ADM4 belum tersedia</b>
                    <div>${alias}</div>
                    <small>
                        Silakan isi ADM4 kamera pada config.json.
                    </small>
                </div>
            `;

            return;
        }

        if (adm4 === currentAdm4) {
            const city = widget.querySelector('.wx-city');
            const errorLocation = widget.querySelector('.error div');
            if (city) city.textContent = alias;
            if (errorLocation) errorLocation.textContent = alias;
            if (widget.querySelector('.loading')) {
                loading(`Memuat cuaca ${alias}...`);
            }
            return;
        }

        currentAdm4 = adm4;
        fetchWeather(adm4, alias);
    } catch (error) {
        loading('Menunggu koneksi VLC...');
    } finally {
        isSyncingWeather = false;
    }
}

syncWeatherToVlc();
setInterval(syncWeatherToVlc, 2000);
