import unittest
from unittest.mock import patch

from app import app, extract_now_playing


class TestCameraMatching(unittest.TestCase):
    @patch(
        "app.load_location_data",
        return_value=[
            {
                "name": "Lokasi Kamera",
                "alias_name": "Alias Internal",
                "stream_url": "rtmp://private.test/live?token=secret",
                "adm4": "34.71.01.1001",
            }
        ],
    )
    def test_cameras_endpoint_returns_title_without_source_url(
        self,
        load_location_data,
    ):
        with app.test_client() as client:
            response = client.get("/cameras")

        self.assertEqual(
            response.get_json(),
            [{"title": "Lokasi Kamera", "adm4": "34.71.01.1001"}],
        )

    @patch("app.load_playlist_metadata", return_value={})
    @patch("app.load_location_data", return_value=[])
    def test_url_in_title_does_not_become_alias(
        self,
        load_location_data,
        load_playlist_metadata,
    ):
        status = {
            "information": {
                "category": {
                    "meta": {
                        "title": "rtmp://example.test/cam?token=secret",
                    }
                }
            },
            "uri": "rtmp://example.test/cam?token=secret",
        }

        result = extract_now_playing(status)

        self.assertEqual(result["alias_name"], "CCTV Aktif")
        self.assertIsNone(result["uri"])

    @patch("app.load_playlist_metadata", return_value={})
    @patch("app.load_location_data", return_value=[])
    def test_unmatched_stream_does_not_expose_url_or_credentials(
        self,
        load_location_data,
        load_playlist_metadata,
    ):
        status = {
            "information": {
                "category": {
                    "meta": {
                        "title": "VIEWCANDIBOKO.STREAM?user=cleon&pass=secret",
                        "filename": "VIEWCANDIBOKO.STREAM?user=cleon&pass=secret",
                    }
                }
            },
            "uri": "rtmp://example.test/cam?user=cleon&pass=secret",
        }

        result = extract_now_playing(status)

        self.assertEqual(result["alias_name"], "CCTV Aktif")
        self.assertIsNone(result["uri"])
        self.assertEqual(result["filename"], "")

    @patch("app.load_location_data")
    def test_playlist_title_matches_endpoint_when_urls_differ(
        self,
        load_location_data,
    ):
        load_location_data.return_value = [
            {
                "name": "CCTV Tugu",
                "alias_name": "Tugu Jogja",
                "stream_url": "rtmp://endpoint/cctv/Tugu.stream",
                "adm4": "34.71.01.1001",
            }
        ]

        status = {
            "information": {
                "category": {
                    "meta": {
                        "title": "CCTV Tugu",
                        "filename": "different-url-name.stream",
                    }
                }
            },
            "uri": "rtmp://playlist/cctv/other-url.stream",
        }

        result = extract_now_playing(status)

        self.assertEqual(result["alias_name"], "Tugu Jogja")
        self.assertEqual(result["camera_name"], "CCTV Tugu")
        self.assertEqual(result["adm4"], "34.71.01.1001")

    @patch("app.load_location_data")
    def test_playlist_title_matches_endpoint_alias(
        self,
        load_location_data,
    ):
        load_location_data.return_value = [
            {
                "name": "CCTV Tugu",
                "alias_name": "Tugu Jogja",
                "stream_url": "",
                "adm4": "34.71.01.1001",
            }
        ]

        status = {
            "information": {
                "category": {
                    "meta": {
                        "title": "Tugu Jogja",
                        "filename": "different-url-name.stream",
                    }
                }
            }
        }

        result = extract_now_playing(status)

        self.assertEqual(result["alias_name"], "Tugu Jogja")
        self.assertEqual(result["adm4"], "34.71.01.1001")

    @patch("app.load_location_data")
    def test_stream_filename_matches_different_endpoint_host(
        self,
        load_location_data,
    ):
        load_location_data.return_value = [
            {
                "name": "Candi Ratu Boko",
                "alias_name": "Candi Ratu Boko",
                "stream_url": (
                    "http://202.169.231.242:8030/cctv-public/"
                    "ViewCandiBoko.stream?user=cleon&pass=cleon123"
                ),
                "adm4": "34.71.01.1001",
            }
        ]

        status = {
            "information": {
                "category": {
                    "meta": {
                        "title": (
                            "Gendin/VIEWCANDIBOKO.STREAM"
                            "?user=cleon&pass=cleon123"
                        ),
                        "filename": (
                            "Gendin/VIEWCANDIBOKO.STREAM"
                            "?user=cleon&pass=cleon123"
                        ),
                    }
                }
            },
            "uri": (
                "rtmp://10.200.253.8:1935/cctv-public/"
                "ViewCandiBoko.stream?user=cleon&pass=cleon123"
            ),
        }

        result = extract_now_playing(status)

        self.assertEqual(result["alias_name"], "Candi Ratu Boko")
        self.assertEqual(result["camera_name"], "Candi Ratu Boko")
        self.assertEqual(result["adm4"], "34.71.01.1001")

    @patch("app.load_location_data")
    def test_multiple_cameras_match_stream_names_across_hosts(
        self,
        load_location_data,
    ):
        load_location_data.return_value = [
            {
                "name": "CCTV Benteng",
                "alias_name": "Benteng Vredeburg",
                "stream_url": "http://192.0.2.10:8030/live/Benteng.stream",
                "adm4": "34.71.01.1001",
            },
            {
                "name": "CCTV Malioboro",
                "alias_name": "Malioboro",
                "stream_url": "http://192.0.2.20:8040/public/Malioboro.stream",
                "adm4": "34.71.01.1002",
            },
            {
                "name": "CCTV Tugu",
                "alias_name": "Tugu Jogja",
                "stream_url": "http://192.0.2.30:8050/cctv/Tugu.stream",
                "adm4": "34.71.01.1003",
            },
        ]

        statuses = [
            (
                "rtmp://10.0.0.10:1935/live/BENTENG.STREAM",
                "Benteng Vredeburg",
                "CCTV Benteng",
                "34.71.01.1001",
            ),
            (
                "rtmp://10.0.0.20:1935/other/MALIOBORO.STREAM",
                "Malioboro",
                "CCTV Malioboro",
                "34.71.01.1002",
            ),
            (
                "rtmp://10.0.0.30:1935/cctv/TUGU.STREAM",
                "Tugu Jogja",
                "CCTV Tugu",
                "34.71.01.1003",
            ),
        ]

        for uri, alias, camera, adm4 in statuses:
            with self.subTest(uri=uri):
                result = extract_now_playing({
                    "information": {
                        "category": {
                            "meta": {},
                        },
                    },
                    "uri": uri,
                })

                self.assertEqual(result["alias_name"], alias)
                self.assertEqual(result["camera_name"], camera)
                self.assertEqual(result["adm4"], adm4)

    @patch("app.load_playlist_metadata")
    @patch("app.load_location_data")
    def test_playlist_alias_maps_different_api_url_to_camera(
        self,
        load_location_data,
        load_playlist_metadata,
    ):
        load_location_data.return_value = [
            {
                "name": "Candi Ratu Boko",
                "alias_name": "Candi Ratu Boko",
                "stream_url": (
                    "http://api.example.test/different/"
                    "DifferentCandi.stream"
                ),
                "adm4": "34.71.01.1001",
            }
        ]
        load_playlist_metadata.return_value = {
            "viewcandiboko": {
                "alias": "Candi Ratu Boko",
                "region": "Public",
            },
        }

        result = extract_now_playing({
            "information": {
                "category": {
                    "meta": {
                        "filename": "ViewCandiBoko.stream",
                    },
                },
            },
            "uri": (
                "rtmp://playlist.example.test/cctv-public/"
                "ViewCandiBoko.stream"
            ),
        })

        self.assertEqual(result["alias_name"], "Candi Ratu Boko")
        self.assertEqual(result["camera_name"], "Candi Ratu Boko")
        self.assertEqual(result["adm4"], "34.71.01.1001")

    @patch("app.load_playlist_metadata")
    @patch("app.load_location_data")
    def test_special_playlist_item_uses_region_camera_adm4(
        self,
        load_location_data,
        load_playlist_metadata,
    ):
        load_location_data.return_value = [
            {
                "name": "Pantauan Wilayah Bantul",
                "alias_name": "Pantauan Wilayah Bantul",
                "stream_url": (
                    "rtmp://api.example.test/vod/"
                    "mp4:Pantauan_Wilayah_Bantul.mp4"
                ),
                "adm4": "34.02.12.2002",
            }
        ]
        load_playlist_metadata.return_value = {
            "transisi_cctv_nataru_2026_bantul.mp4": {
                "alias": "CCTV Nataru 2026 Bantul",
                "region": "Bantul",
            },
        }

        result = extract_now_playing({
            "information": {
                "category": {
                    "meta": {
                        "filename": (
                            "mp4:Transisi_CCTV_Nataru_2026_Bantul.mp4"
                        ),
                    },
                },
            },
            "uri": (
                "rtmp://playlist.example.test/vod/"
                "mp4:Transisi_CCTV_Nataru_2026_Bantul.mp4"
            ),
        })

        self.assertEqual(result["alias_name"], "CCTV Nataru 2026 Bantul")
        self.assertEqual(result["camera_name"], "Pantauan Wilayah Bantul")
        self.assertEqual(result["adm4"], "34.02.12.2002")

    @patch("app.load_playlist_metadata")
    @patch("app.load_location_data")
    def test_mp4_filename_matches_daftar_kamera(
        self,
        load_location_data,
        load_playlist_metadata,
    ):
        load_location_data.return_value = [
            {
                "name": "Transisi_CCTV_Nataru_2026_Bantul.mp4",
                "alias_name": "CCTV Nataru Bantul",
                "stream_url": (
                    "rtmp://103.255.15.222:1935/vod/"
                    "mp4:Transisi_CCTV_Nataru_2026_Bantul.mp4"
                ),
                "adm4": "34.02.12.2002",
            },
            {
                "name": "mp4:Prakiraan_Cuaca_Bantul",
                "alias_name": "Prakiraan Cuaca Bantul",
                "stream_url": (
                    "rtmp://103.255.15.222:1935/vod/"
                    "mp4:Prakiraan_Cuaca_Bantul.mp4"
                ),
                "adm4": "34.02.08.2003",
            },
        ]
        load_playlist_metadata.return_value = {}

        statuses = [
            (
                "mp4:Transisi_CCTV_Nataru_2026_Bantul.mp4",
                "CCTV Nataru Bantul",
                "34.02.12.2002",
            ),
            (
                "mp4:Prakiraan_Cuaca_Bantul.mp4",
                "Prakiraan Cuaca Bantul",
                "34.02.08.2003",
            ),
        ]

        for filename, alias, adm4 in statuses:
            with self.subTest(filename=filename):
                result = extract_now_playing({
                    "information": {
                        "category": {
                            "meta": {
                                "filename": filename,
                            },
                        },
                    },
                    "state": "playing",
                    "time": 1,
                })

                self.assertEqual(result["alias_name"], alias)
                self.assertEqual(result["adm4"], adm4)


if __name__ == "__main__":
    unittest.main()
