#!/usr/bin/env python3

import os
import time
import logging
from logging.handlers import RotatingFileHandler
import requests
import xml.etree.ElementTree as ET
from dotenv import load_dotenv

load_dotenv()

# ---------------- Configuration ----------------
# Point this at your spare/test VLC (port 8000) while testing, switch to
# the live one (port 8007) once you're confident in the behavior.
VLC_HOST = os.environ.get("WATCHDOG_VLC_HOST", "http://172.16.100.158:8080").rstrip("/")
VLC_PORT = int(os.environ.get("WATCHDOG_VLC_PORT", "5055")) if os.environ.get("WATCHDOG_VLC_PORT", "") else None
VLC_PASSWORD = os.environ.get("VLC_PASSWORD", "jitv2026")

CAMERA_DURATION_SECONDS = 30.0   # healthy CCTV: exactly 60 seconds
DEAD_TIMEOUT_SECONDS = 8.0      # dead/stuck CCTV: skip after 8 seconds without progress
POLL_INTERVAL_SECONDS = 0.25   # fast polling so the 60s switch is not late
SKIP_COOLDOWN_SECONDS = 2.0     # protection against duplicate skip commands
PLAYLIST_REFRESH_SECONDS = 60.0 # refresh playlist order periodically

# Telegram alerting -- optional. Put credentials in .env, not source code.
TELEGRAM_ENABLED = os.environ.get("TELEGRAM_ENABLED", "false").lower() == "true"
TELEGRAM_BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "8788635084:AAG6EOaU669ylGpR5PT_cjCLWSVKg9Do9xY")
TELEGRAM_CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID", "-1003996695327")


# Logging -- writes both to console (if attached) and to a rotating log
# file next to the script, so output is still visible when run headless
# via Task Scheduler with no console attached.
LOG_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "logs")
LOG_FILE = os.path.join(LOG_DIR, "watchdog.log")
LOG_MAX_BYTES = 5 * 1024 * 1024   # rotate after 5 MB
LOG_BACKUP_COUNT = 5              # keep 5 old log files

# -------------------------------------------------

if VLC_PORT:
    if VLC_HOST.startswith("http://") or VLC_HOST.startswith("https://"):
        BASE_URL = f"{VLC_HOST}:{VLC_PORT}"
    else:
        BASE_URL = f"http://{VLC_HOST}:{VLC_PORT}"
else:
    BASE_URL = VLC_HOST if (VLC_HOST.startswith("http://") or VLC_HOST.startswith("https://")) else f"http://{VLC_HOST}"
STATUS_URL = f"{BASE_URL}/requests/status.xml"

os.makedirs(LOG_DIR, exist_ok=True)

log = logging.getLogger("vlc_watchdog")
log.setLevel(logging.INFO)

_formatter = logging.Formatter("%(asctime)s [%(levelname)s] %(message)s")

import sys
if sys.stderr is not None:
    # Only attach a console handler if we actually have a console/stderr to
    # write to. When launched via pythonw.exe (no console window), stderr
    # is None and a StreamHandler would raise errors on every log call.
    _console_handler = logging.StreamHandler()
    _console_handler.setFormatter(_formatter)
    log.addHandler(_console_handler)

_file_handler = RotatingFileHandler(
    LOG_FILE, maxBytes=LOG_MAX_BYTES, backupCount=LOG_BACKUP_COUNT, encoding="utf-8"
)
_file_handler.setFormatter(_formatter)
log.addHandler(_file_handler)


def get_status():
    """Fetch and parse VLC's status.xml. Returns dict or None on failure."""
    try:
        resp = requests.get(
            STATUS_URL,
            auth=("", VLC_PASSWORD) if VLC_PASSWORD else None,
            timeout=5,
        )
        resp.raise_for_status()
        root = ET.fromstring(resp.content)

        def find_text(tag, default=None):
            el = root.find(tag)
            return el.text if el is not None and el.text is not None else default

        # current track name, if available, from the nested <info> tags
        name = None
        info_root = root.find("./information/category[@name='meta']")
        if info_root is not None:
            for info in info_root.findall("info"):
                if info.get("name") == "filename":
                    name = info.text

        return {
            "state": find_text("state", "unknown"),
            "time": float(find_text("time", "0") or 0),
            "length": float(find_text("length", "0") or 0),
            "current_item_id": find_text("currentplid", None),
            "name": name,
        }
    except requests.exceptions.RequestException as e:
        log.error(f"Could not reach VLC HTTP interface: {e}")
        return None
    except ET.ParseError as e:
        log.error(f"Could not parse VLC status.xml (check password?): {e}")
        return None


def get_playlist_order():
    """
    Fetch playlist.xml and return (ordered_list_of_ids, id_to_name_dict).
    Used to detect when VLC silently jumps over an item (e.g. an instantly
    unreachable/offline camera) between two of our polls.
    """
    try:
        resp = requests.get(
            f"{BASE_URL}/requests/playlist.xml",
            auth=("", VLC_PASSWORD) if VLC_PASSWORD else None,
            timeout=5,
        )
        resp.raise_for_status()
        root = ET.fromstring(resp.content)

        # The real playlist items live under the node named "Playlist"
        # (a separate "Media Library" node may also exist and should be ignored).
        playlist_node = root.find(".//node[@name='Playlist']")
        if playlist_node is None:
            playlist_node = root  # fallback: use whatever we got

        order = []
        names = {}
        for leaf in playlist_node.findall(".//leaf"):
            leaf_id = leaf.get("id")
            order.append(leaf_id)
            names[leaf_id] = leaf.get("name")
        return order, names
    except requests.exceptions.RequestException as e:
        log.error(f"Could not fetch playlist.xml: {e}")
        return None, None
    except ET.ParseError as e:
        log.error(f"Could not parse playlist.xml: {e}")
        return None, None


def send_telegram_alert(message):
    """Send a message to the configured Telegram group via the Bot API.
    Message may contain basic HTML formatting tags (<b>, <i>, etc.)."""
    if not TELEGRAM_ENABLED:
        return
    if not TELEGRAM_BOT_TOKEN or not TELEGRAM_CHAT_ID:
        log.warning("Telegram alert skipped: bot token or chat id not configured.")
        return

    url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
    try:
        resp = requests.post(
            url,
            data={
                "chat_id": TELEGRAM_CHAT_ID,
                "text": message,
                "parse_mode": "HTML",
            },
            timeout=10,
        )
        if not resp.ok:
            log.error(f"Telegram alert failed: {resp.status_code} {resp.text}")
    except requests.exceptions.RequestException as e:
        log.error(f"Telegram alert failed: {e}")


def send_next():
    """Tell VLC to skip to the next playlist item."""
    url = f"{BASE_URL}/requests/status.xml"
    try:
        requests.get(
            url,
            params={"command": "pl_next"},
            auth=("", VLC_PASSWORD) if VLC_PASSWORD else None,
            timeout=5,
        )
        log.warning("Sent pl_next command -> skipping to next CCTV stream.")
    except requests.exceptions.RequestException as e:
        log.error(f"Failed to send pl_next command: {e}")


def main():
    log.info(f"Starting VLC CCTV watchdog against {BASE_URL}")
    log.info(f"CCTV duration: {CAMERA_DURATION_SECONDS}s, dead timeout: {DEAD_TIMEOUT_SECONDS}s, poll every {POLL_INTERVAL_SECONDS}s")

    current_item_id = None
    item_started_monotonic = None
    stuck_since_monotonic = None
    last_progress_time = 0
    last_skip_monotonic = None  # when we last fired pl_next, for cooldown tracking
    we_triggered_last_skip = False  # distinguishes our own skips from VLC's own auto-advance

    playlist_order, playlist_names = get_playlist_order()
    last_playlist_refresh = time.monotonic()

    while True:
        # Periodically refresh the playlist order in case it changed
        if time.monotonic() - last_playlist_refresh > PLAYLIST_REFRESH_SECONDS:
            new_order, new_names = get_playlist_order()
            if new_order:
                playlist_order, playlist_names = new_order, new_names
            last_playlist_refresh = time.monotonic()

        status = get_status()

        if status is None:
            time.sleep(POLL_INTERVAL_SECONDS)
            continue

        item_id = status["current_item_id"]
        state = status["state"]
        play_time = status["time"]
        name = status["name"] or "unknown"

        # Detect that the playlist has moved to a new item
        if item_id != current_item_id:
            previous_item_id = current_item_id

            # Check whether VLC silently jumped over one or more items
            # (e.g. an instantly-refused/offline camera) between our last
            # poll and this one -- but only if this transition wasn't the
            # result of a skip WE just triggered.
            if (
                previous_item_id is not None
                and not we_triggered_last_skip
                and playlist_order
                and previous_item_id in playlist_order
                and item_id in playlist_order
            ):
                prev_idx = playlist_order.index(previous_item_id)
                new_idx = playlist_order.index(item_id)
                expected_idx = (prev_idx + 1) % len(playlist_order)

                if new_idx != expected_idx:
                    # One or more items between prev_idx and new_idx were
                    # never seen as "current" by us -- VLC skipped them on
                    # its own, almost certainly because they failed instantly.
                    skipped_ids = []
                    i = expected_idx
                    while i != new_idx:
                        skipped_ids.append(playlist_order[i])
                        i = (i + 1) % len(playlist_order)

                    skipped_names = [playlist_names.get(sid, sid) for sid in skipped_ids]
                    log.warning(
                        f"VLC silently skipped {len(skipped_names)} item(s) without "
                        f"our watchdog testing them: {', '.join(skipped_names)}"
                    )
                    timestamp = time.strftime("%Y-%m-%d %H:%M:%S")
                    bullet_list = "\n".join(f"• {n}" for n in skipped_names)
                    plural = "s" if len(skipped_names) != 1 else ""
                    send_telegram_alert(
                        f"🚨 <b>CCTV Watchdog Alert</b>\n"
                        f"<b>Issue:</b> Instant failure (offline/unreachable)\n"
                        f"<b>Recording{plural} affected:</b>\n"
                        f"{bullet_list}\n"
                        f"<b>Time:</b> {timestamp}"
                    )

            we_triggered_last_skip = False
            current_item_id = item_id
            item_started_monotonic = time.monotonic()
            stuck_since_monotonic = None
            last_progress_time = play_time
            log.info(f"Now watching item id={item_id} ({name}), state={state}")

        else:
            # Same item: enforce a maximum display duration of exactly 60 seconds.
            # A healthy stream advances play_time; a dead/stuck stream does not.
            elapsed = time.monotonic() - item_started_monotonic
            in_cooldown = (
                last_skip_monotonic is not None
                and (time.monotonic() - last_skip_monotonic) < SKIP_COOLDOWN_SECONDS
            )

            # Dead/unreachable camera detection uses a SEPARATE stuck timer.
            # Important: it must NOT use item_started_monotonic, otherwise a
            # normal stream that briefly buffers can be skipped early.
            now = time.monotonic()
            if play_time > last_progress_time:
                # VLC time advanced: stream is healthy. Clear any previous
                # buffering/stuck period and continue the 60-second slot.
                last_progress_time = play_time
                stuck_since_monotonic = None
            elif stuck_since_monotonic is None:
                # Start the dead/stuck timer only when progress actually stops.
                stuck_since_monotonic = now

            if stuck_since_monotonic is not None:
                elapsed_stuck = now - stuck_since_monotonic
                if elapsed_stuck >= DEAD_TIMEOUT_SECONDS and not in_cooldown:
                    log.warning(
                        f"CCTV '{name}' appears dead/stuck at {play_time}s for "
                        f"{elapsed_stuck:.0f}s -> skipping to next CCTV."
                    )
                    send_next()
                    timestamp = time.strftime("%Y-%m-%d %H:%M:%S")
                    send_telegram_alert(
                        f"⚠️ <b>CCTV Watchdog Alert</b>\n"
                        f"<b>Issue:</b> CCTV dead/unreachable\n"
                        f"<b>Recording affected:</b>\n"
                        f"• {name}\n"
                        f"<b>Action:</b> Skipped to next CCTV\n"
                        f"<b>Time:</b> {timestamp}"
                    )
                    last_skip_monotonic = now
                    we_triggered_last_skip = True
                    current_item_id = None

            # If the stream is healthy, switch at 60 seconds.
            # The timer is based on the moment VLC changed to this playlist item,
            # so each CCTV gets the same 60-second slot.
            if current_item_id == item_id and elapsed >= CAMERA_DURATION_SECONDS and not in_cooldown:
                log.info(
                    f"60 seconds reached for CCTV '{name}' (id={item_id}) -> next CCTV."
                )
                send_next()
                last_skip_monotonic = time.monotonic()
                we_triggered_last_skip = True
                current_item_id = None

        time.sleep(POLL_INTERVAL_SECONDS)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        log.info("Watchdog stopped by user.")
    except Exception:
        log.exception("Watchdog crashed with an unhandled exception.")
        raise