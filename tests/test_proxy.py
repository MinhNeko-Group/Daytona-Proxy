import base64
import unittest

from proxy import _authorized, _destination_allowed, _parse_authority, _valid_token


class ProxyHelperTests(unittest.TestCase):
    def setUp(self):
        self.token = "a-very-long-random-token-value-123456"

    def test_token_minimum_length(self):
        self.assertTrue(_valid_token(self.token))
        self.assertFalse(_valid_token("short"))

    def test_basic_proxy_auth_with_token_as_username(self):
        encoded = base64.b64encode((self.token + ":").encode()).decode()
        self.assertTrue(_authorized("Basic " + encoded, self.token))

    def test_basic_proxy_auth_with_token_as_password(self):
        encoded = base64.b64encode(("daytona:" + self.token).encode()).decode()
        self.assertTrue(_authorized("Basic " + encoded, self.token))

    def test_reject_wrong_or_malformed_auth(self):
        self.assertFalse(_authorized(None, self.token))
        self.assertFalse(_authorized("Basic not-base64!", self.token))
        self.assertFalse(_authorized("Bearer wrong", self.token))

    def test_bearer_auth(self):
        self.assertTrue(_authorized("Bearer " + self.token, self.token))

    def test_parse_authority(self):
        self.assertEqual(_parse_authority("example.com:443"), ("example.com", 443))
        self.assertEqual(_parse_authority("[2001:db8::1]:8443"), ("2001:db8::1", 8443))
        with self.assertRaises(ValueError):
            _parse_authority("example.com")
        with self.assertRaises(ValueError):
            _parse_authority("user@example.com:443")

    def test_destination_ip_policy(self):
        self.assertTrue(_destination_allowed("8.8.8.8", False))
        self.assertFalse(_destination_allowed("127.0.0.1", False))
        self.assertFalse(_destination_allowed("10.1.2.3", False))
        self.assertTrue(_destination_allowed("127.0.0.1", True))


if __name__ == "__main__":
    unittest.main()
