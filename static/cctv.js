async function updateAlias() {
    const alias = document.getElementById('alias');
    const camera = document.getElementById('camera');
    const status = document.getElementById('status');

    try {
        const response = await fetch(`/now?t=${Date.now()}`, { cache: 'no-store' });
        const data = await response.json();

        alias.textContent = data.alias_name || data.title || 'Loading...';
        camera.textContent = data.camera_name || '';
        status.textContent = `VLC: ${data.state || 'unknown'}`;
        status.className = `status state-${data.state || 'unknown'}`;
    } catch (error) {
        alias.textContent = 'Menunggu koneksi VLC...';
        camera.textContent = '';
        status.textContent = 'VLC: offline';
        status.className = 'status state-offline';
    }
}

updateAlias();
setInterval(updateAlias, 2000);
