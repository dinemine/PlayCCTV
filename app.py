from __future__ import annotations

import os
import threading
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Dict
from urllib.parse import unquote, urlsplit
import xml.etree.ElementTree as ET

import requests
from dotenv import load_dotenv
from flask import Flask, jsonify, render_template, request

from logger import log_exception

load_dotenv()

app = Flask(
    __name__,
    template_folder="templates",
    static_folder="static"
)


# CONFIG

DAFTAR_KAMERA_URL = os.environ.get(
    "DAFTAR_KAMERA_URL",
    "http://10.200.253.2:8040/daftar_kamera",
)

DAFTAR_KAMERA_CACHE_SECONDS = float(
    os.environ.get("DAFTAR_KAMERA_CACHE_SECONDS", "15")
)

BMKG_URL = "https://api.bmkg.go.id/publik/prakiraan-cuaca"
BMKG_TIMEZONE = timezone(timedelta(hours=7))

_location_cache: list = []
_location_cache_at: float = 0.0
_playlist_metadata_cache: Dict[str, Dict[str, str]] = {}
_playlist_metadata_cache_at: float = 0.0
_bmkg_cache: Dict[str, Dict[str, Any]] = {}
_bmkg_cache_lock = threading.Lock()
_bmkg_request_locks: Dict[str, threading.Lock] = {}



# CAMERA

def _is_safe_label(value: str) -> bool:
    text = str(value or "").strip()
    if not text:
        return False

    lower = text.casefold()
    return (
        "://" not in text
        and "?" not in text
        and "@" not in text
        and "pass=" not in lower
        and "password=" not in lower
        and "token=" not in lower
    )


def _normalize_camera(cam: Dict[str, Any]) -> Dict[str, str]:

    name = (
        cam.get("title")
        or cam.get("name")
        or ""
    )

    alias_name = (
        cam.get("alias")
        or cam.get("alias_name")
        or ""
    )

    stream_url = (
        cam.get("url")
        or cam.get("stream_url")
        or ""
    )

    adm4 = (
        cam.get("adm4")
        or ""
    )

    return {
        "name": str(name).strip(),
        "alias_name": str(alias_name).strip(),
        "stream_url": str(stream_url).strip(),
        "adm4": str(adm4).strip(),
    }


def load_location_data() -> list:
    """
    Mengambil daftar kamera dari /daftar_kamera.
    ADM4 ikut diambil dari setiap kamera.
    """

    global _location_cache
    global _location_cache_at

    now = time.monotonic()

    if (
        _location_cache
        and (now - _location_cache_at)
        < DAFTAR_KAMERA_CACHE_SECONDS
    ):
        return _location_cache

    try:

        resp = requests.get(
            DAFTAR_KAMERA_URL,
            timeout=5
        )

        resp.raise_for_status()

        payload = resp.json()

        raw_cameras = (
            payload.get("data", [])
            if isinstance(payload, dict)
            else payload
        )

        items = []

        for cam in raw_cameras:

            normalized = _normalize_camera(cam)

            if normalized["alias_name"]:

                items.append(normalized)

        _location_cache = items
        _location_cache_at = now

        return items

    except Exception as e:

        log_exception(
        e,
        context="FAILED daftar kamera",
        logger_name="kamera",
    )

        return _location_cache


def load_playlist_metadata() -> Dict[str, Dict[str, str]]:
    """Map playlist stream filenames to alias and region metadata."""

    global _playlist_metadata_cache
    global _playlist_metadata_cache_at

    now = time.monotonic()

    if (
        _playlist_metadata_cache
        and (now - _playlist_metadata_cache_at)
        < DAFTAR_KAMERA_CACHE_SECONDS
    ):
        return _playlist_metadata_cache

    playlist_path = os.path.join(
        os.path.dirname(os.path.abspath(__file__)),
        os.environ.get("PLAYLIST_REGULAR_PATH", "cctvRegular.xspf"),
    )

    try:
        root = ET.parse(playlist_path).getroot()
        metadata: Dict[str, Dict[str, str]] = {}

        for track in root.findall(".//{*}track"):
            location = track.find("{*}location")
            if location is None or not location.text:
                continue

            alias = ""
            region = ""
            for annotation in track.findall("{*}annotation"):
                annotation_text = (annotation.text or "").strip()
                if annotation_text.startswith("Alias:"):
                    alias = annotation_text.partition(":")[2].strip()
                elif annotation_text.startswith("Wilayah:"):
                    region = annotation_text.partition(":")[2].strip()

            stream_key = _stream_match_key(location.text)
            if stream_key and alias:
                metadata[stream_key] = {
                    "alias": alias,
                    "region": region,
                }

        _playlist_metadata_cache = metadata
        _playlist_metadata_cache_at = now
        return metadata

    except Exception as e:
        log_exception(
            e,
            context="FAILED membaca playlist regular",
            logger_name="kamera",
        )
        return _playlist_metadata_cache


def _find_region_camera(
    location_items: list,
    region: str,
) -> Dict[str, str]:
    """Find the regional Pantauan Wilayah item used by special playlist tracks."""

    region_key = _normalize_match_key(region)
    if not region_key:
        return {}

    candidates = []

    for loc in location_items:
        name_key = _normalize_match_key(loc["name"])
        alias_key = _normalize_match_key(loc["alias_name"])
        stream_url = loc["stream_url"]

        if (
            region_key not in name_key
            and region_key not in alias_key
        ):
            continue

        if "/vod/" not in stream_url.lower():
            continue

        candidates.append(loc)

    expected = f"pantauan wilayah {region_key}"
    for loc in candidates:
        if (
            _normalize_match_key(loc["name"]) == expected
            or _normalize_match_key(loc["alias_name"]) == expected
        ):
            return loc

    return candidates[0] if candidates else {}



# VLC

def get_vlc_status() -> Dict[str, Any]:

    host = os.environ.get(
        "VLC_HOST",
        "http://10.200.253.7:8080"
    ).rstrip("/")

    password = os.environ.get(
        "VLC_PASSWORD",
        ""
    )

    status_url = (
        f"{host}/requests/status.json"
    )

    response = requests.get(
        status_url,
        auth=("", password),
        timeout=3
    )

    response.raise_for_status()

    return response.json()


def _filename_from_status(
    status: Dict[str, Any]
) -> str:

    info = status.get(
        "information",
        {}
    )

    category = info.get(
        "category",
        {}
    )

    meta = (
        category.get("meta", {})
        if isinstance(category, dict)
        else {}
    )

    filename = str(
        meta.get("filename")
        or ""
    ).strip()

    if filename.endswith(".stream"):

        filename = filename[:-7]

    return filename


def _normalize_match_key(value: Any) -> str:

    return str(value or "").strip().casefold()


def _stream_match_key(value: Any) -> str:

    raw_value = str(value or "").strip()

    if not raw_value:
        return ""

    if raw_value.casefold().startswith("mp4:"):
        raw_value = raw_value[4:]

    try:
        parsed = urlsplit(raw_value)
        path = parsed.path
    except ValueError:
        path = raw_value.split("?", 1)[0].split("#", 1)[0]

    path = unquote(path).replace("\\", "/")
    filename = path.rsplit("/", 1)[-1].strip()

    if filename.casefold().startswith("mp4:"):
        filename = filename[4:]

    if filename.casefold().endswith(".stream"):
        filename = filename[:-7]

    return _normalize_match_key(filename)


def _matches_location(
    loc: Dict[str, str],
    candidate: str,
) -> bool:

    candidate_key = _normalize_match_key(candidate)

    if not candidate_key:
        return False

    if candidate_key in {
        _normalize_match_key(loc["name"]),
        _normalize_match_key(loc["alias_name"]),
    }:
        return True

    candidate_stream_key = _stream_match_key(candidate)
    location_stream_key = _stream_match_key(loc["stream_url"])

    return bool(
        candidate_stream_key
        and location_stream_key
        and candidate_stream_key == location_stream_key
    )



# CURRENT CAMERA

def extract_now_playing(
    status: Dict[str, Any]
) -> Dict[str, Any]:

    info = status.get(
        "information",
        {}
    )

    category = info.get(
        "category",
        {}
    )

    meta = (
        category.get("meta", {})
        if isinstance(category, dict)
        else {}
    )

    meta_title = str(
        meta.get("title")
        or ""
    ).strip()

    filename = _filename_from_status(status)

    location_items = load_location_data()
    playlist_metadata = load_playlist_metadata()

    uri = (
        status.get("uri")
        or meta.get("url")
    )

    alias_name = ""
    camera_name = filename
    adm4 = ""


    # COCOKKAN JUDUL, FILE, DAN URI VLC

    candidates = (
        meta_title,
        filename,
        str(uri or "").strip(),
    )

    playlist_key = _stream_match_key(uri or filename)
    playlist_info = playlist_metadata.get(playlist_key, {})
    playlist_alias = playlist_info.get("alias", "")
    playlist_region = playlist_info.get("region", "")

    if playlist_alias:
        candidates += (playlist_alias,)

    for candidate in candidates:

        if not candidate:
            continue

        for loc in location_items:

            if _matches_location(loc, candidate):

                alias_name = loc["alias_name"]
                camera_name = loc["name"]
                adm4 = loc["adm4"]

                break

        if alias_name:
            break

    if not alias_name and playlist_region:
        region_camera = _find_region_camera(
            location_items,
            playlist_region,
        )

        if region_camera:
            alias_name = playlist_alias or region_camera["alias_name"]
            camera_name = region_camera["name"]
            adm4 = region_camera["adm4"]


    # FALLBACK

    if not alias_name:
        if _is_safe_label(playlist_alias):
            alias_name = playlist_alias
        elif _is_safe_label(meta_title):
            alias_name = meta_title
        else:
            alias_name = "CCTV Aktif"
    elif not _is_safe_label(alias_name):
        alias_name = "CCTV Aktif"

    if not _is_safe_label(camera_name):
        camera_name = ""

    return {

        "title": alias_name,

        "alias_name": alias_name,

        "camera_name": camera_name,

        "filename": "",

        "adm4": adm4,

        "uri": None,

        "state": (
            status.get("state")
            or "unknown"
        ),

        "position": status.get(
            "position"
        ),

        "time": status.get(
            "time"
        ),

        "length": status.get(
            "length"
        ),

        "current_item_id": status.get(
            "currentplid"
        ),
    }



# PAGE

@app.get("/")
def index():

    return render_template(
        "index.html"
    )


@app.get("/cctv")
def cctv_page():

    return render_template(
        "index.html"
    )


@app.get("/cuaca")
def weather_page():

    return render_template(
        "cuaca.html"
    )



# NOW

@app.get("/now")
def now():

    try:

        status = get_vlc_status()

        return jsonify(
            extract_now_playing(status)
        )

    except requests.RequestException as e:

        return jsonify({

            "title": "Loading...",

            "alias_name": "Loading...",

            "camera_name": "",

            "filename": "",

            "adm4": "",

            "uri": None,

            "state": "offline",

            "position": None,

            "time": None,

            "length": None,

            "current_item_id": None,

            "error": str(e),

        }), 200


# =========================================================
# CAMERAS
# =========================================================

@app.get("/cameras")
def cameras():

    safe_cameras = [
        {
            "title": cam["name"],
            "adm4": cam["adm4"],
        }
        for cam in load_location_data()
    ]

    return jsonify(safe_cameras)



# CUACA BMKG

BMKG_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "id-ID,id;q=0.9,en-US;q=0.8,en;q=0.7",
    "Referer": "https://www.bmkg.go.id/",
}

def build_error_payload(exc: BaseException, fallback_message: str = "Terjadi kesalahan pada server", adm4: str = "", camera: str = "", alias: str = ""):
    exc_type = type(exc).__name__
    detail = str(exc).strip() or exc_type
    user_message = f"{fallback_message} ({exc_type})"

    if isinstance(exc, requests.exceptions.HTTPError) and exc.response is not None:
        code = exc.response.status_code
        body_snippet = (exc.response.text or "").strip().replace("\n", " ")[:240]
        user_message = f"HTTP {code} dari BMKG" + (f": {body_snippet}" if body_snippet else "")
        detail = f"{exc_type} [HTTP {code}]: {body_snippet or detail}"
    elif isinstance(exc, requests.exceptions.Timeout):
        user_message = "Koneksi ke BMKG timeout (melebihi batas waktu)"
        detail = f"{exc_type}: {detail}"
    elif isinstance(exc, requests.exceptions.ConnectionError):
        user_message = "Gagal terhubung ke jaringan/BMKG dari server"
        detail = f"{exc_type}: {detail}"
    elif isinstance(exc, ValueError):
        user_message = "Respons dari BMKG bukan JSON yang valid"
        detail = f"{exc_type}: {detail}"
    else:
        user_message = f"{fallback_message}: {detail}"

    return {
        "status": False,
        "message": user_message,
        "error": detail,
        "error_type": exc_type,
        "adm4": adm4,
        "camera": camera,
        "alias": alias,
        "data": None,
    }

@app.get("/cuaca-data")
def cuaca_data():
    adm4 = ""
    camera_name = ""
    alias_name = ""
    now = datetime.now(BMKG_TIMEZONE)
    hour_start = now.replace(minute=0, second=0, microsecond=0)
    next_update = hour_start + timedelta(hours=1)
    hour_key = hour_start.isoformat()

    try:
        adm4_param = (request.args.get("adm4") or "").strip()
        alias_param = (request.args.get("alias") or "").strip()

        adm4 = adm4_param
        if adm4:
            alias_name = alias_param
        else:
            current = extract_now_playing(get_vlc_status())
            adm4 = current.get("adm4", "").strip()
            camera_name = current.get("camera_name", "")
            alias_name = alias_param or current.get("alias_name", "")

        if not adm4:
            return jsonify({
                "status": False,
                "message": "ADM4 kamera belum diisi",
                "adm4": "",
                "camera": camera_name,
                "alias": alias_name,
                "data": None,
            }), 200

        with _bmkg_cache_lock:
            request_lock = _bmkg_request_locks.setdefault(
                adm4,
                threading.Lock(),
            )

        with request_lock:
            with _bmkg_cache_lock:
                cached = _bmkg_cache.get(adm4)
            if cached and cached["hour"] == hour_key:
                data = cached["data"]
            else:
                response = requests.get(
                    BMKG_URL,
                    params={"adm4": adm4},
                    headers=BMKG_HEADERS,
                    timeout=10,
                )
                response.raise_for_status()
                data = response.json()
                with _bmkg_cache_lock:
                    _bmkg_cache[adm4] = {
                        "hour": hour_key,
                        "data": data,
                    }

        return jsonify({
            "status": True,
            "adm4": adm4,
            "camera": camera_name,
            "alias": alias_name,
            "hour_start": hour_start.isoformat(),
            "next_update": next_update.isoformat(),
            "data": data,
        }), 200

    except Exception as e:
        log_exception(
            e,
            context="FAILED BMKG",
            logger_name="BMKG",
        )
        payload = build_error_payload(
                e,
                fallback_message="Gagal mengambil data BMKG",
                adm4=adm4,
                camera=camera_name,
                alias=alias_name,
            )
        payload["hour_start"] = hour_start.isoformat()
        payload["next_update"] = next_update.isoformat()
        import traceback
        payload["trace_tail"] = traceback.format_exc().splitlines()[-4:]
        return jsonify(payload), 200


# HEALTH
@app.get("/health")
def health():

    try:

        status = get_vlc_status()

        return jsonify({

            "ok": True,

            "vlc": True,

            "state":
                status.get("state"),

            "current_item_id":
                status.get(
                    "currentplid"
                ),

        })

    except Exception as e:

        log_exception(
        e,
        context="Health",
        logger_name="VLC",
    )

        return jsonify({

            "ok": False,

            "vlc": False,

            "error": str(e)

        }), 503



# RUN
if __name__ == "__main__":

    app.run(

        host="0.0.0.0",

        port=int(
            os.environ.get(
                "PORT",
                "5055"
            )
        ),

        threaded=True,

        debug=False,
    )
