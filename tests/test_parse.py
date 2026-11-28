import unittest

from app import derive_title_from_uri


class TestDeriveTitleFromUri(unittest.TestCase):
    def test_basic(self):
        uri = "rtmp://103.255.15.138:1935/cctv-public/ViewTugu.stream"
        self.assertEqual(derive_title_from_uri(uri), "View Tugu")

    def test_with_underscore(self):
        uri = "rtmp://host/cctv-public/View_Gunung_Merapi.stream"
        self.assertEqual(derive_title_from_uri(uri), "View Gunung Merapi")

    def test_empty(self):
        self.assertEqual(derive_title_from_uri(None), "Unknown")


if __name__ == "__main__":
    unittest.main()
