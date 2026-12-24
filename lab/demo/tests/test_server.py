import unittest
from server import payload
class ServerTest(unittest.TestCase):
    def test_health(self):
        self.assertEqual(payload("/healthz"),(200,{"status":"ok"}))
    def test_not_found(self):
        self.assertEqual(payload("/missing")[0],404)
    def test_version(self):
        self.assertEqual(payload("/")[1]["version"],"1.0.0")
