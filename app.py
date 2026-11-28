from __future__ import annotations

import os
import time
from typing import Any, Dict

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

_location_cache: list = []
_location_cache_at: float = 0.0



# CAMERA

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



# VLC

def get_vlc_status() -> Dict[str, Any]:

    host = os.environ.get(
        "VLC_HOST",
        "http://10.200.253.4:8080"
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

    alias_name = ""
    camera_name = filename
    adm4 = ""


    # 1. COCOKKAN NAMA FILE VLC

    if filename:

        for loc in location_items:

            if loc["name"] == filename:

                alias_name = loc["alias_name"]
                camera_name = loc["name"]
                adm4 = loc["adm4"]

                break


    # 2. FALLBACK BERDASARKAN STREAM URL

    if not alias_name and filename:

        for loc in location_items:

            stream_url = loc["stream_url"]

            if (
                stream_url == filename
                or stream_url.endswith(
                    f"/{filename}"
                )
                or stream_url.endswith(
                    f"/{filename}.stream"
                )
            ):

                alias_name = loc["alias_name"]
                camera_name = loc["name"]
                adm4 = loc["adm4"]

                break

    
    # 3. FALLBACK

    if not alias_name:

        alias_name = (
            meta_title
            or filename
            or "Loading..."
        )

    return {

        "title": alias_name,

        "alias_name": alias_name,

        "camera_name": camera_name,

        "filename": filename,

        "adm4": adm4,

        "uri": (
            status.get("uri")
            or meta.get("url")
        ),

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

    return jsonify(
        load_location_data()
    )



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
    try:
        adm4_param = (request.args.get("adm4") or "").strip()
        alias_param = (request.args.get("alias") or "").strip()

        status = get_vlc_status()
        current = extract_now_playing(status)

        adm4 = adm4_param or current.get("adm4", "").strip()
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

        response = requests.get(
            BMKG_URL,
            params={"adm4": adm4},
            headers=BMKG_HEADERS,
            timeout=10,
        )
        response.raise_for_status()
        data = response.json()

        return jsonify({
            "status": True,
            "adm4": adm4,
            "camera": camera_name,
            "alias": alias_name,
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