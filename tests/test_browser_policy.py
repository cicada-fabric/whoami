import socket
import unittest

from whoami.browser_policy import HOSTS, allowed_redirect, allowed_request, is_profile
from whoami.browser_proxy import BrowserProxy


class ScopeTests(unittest.TestCase):
    def test_only_selected_profile_resources_and_opted_in_login(self):
        def allowed(url, method="GET", *, navigation=True, login=False):
            return allowed_request(url, method, navigation, "fixture-user", login)

        self.assertTrue(is_profile("https://github.com/Fixture-User", "fixture-user"))
        self.assertTrue(allowed("https://github.com/fixture-user"))
        self.assertTrue(
            allowed(
                "https://github.githubassets.com/assets/fixture.css", navigation=False
            )
        )
        self.assertTrue(allowed("https://github.com/session", "POST", login=True))
        self.assertFalse(allowed("https://github.com/session", "POST"))
        self.assertFalse(allowed("https://github.com/fixture-user", "POST", login=True))
        self.assertFalse(
            allowed("https://github.com/settings/profile", "PATCH", login=True)
        )
        self.assertFalse(allowed("https://github.com/other-user", login=True))
        self.assertFalse(allowed("https://api.github.com/user", navigation=False))
        self.assertFalse(allowed("http://github.com/fixture-user"))
        self.assertFalse(allowed("https://github.com:123/fixture-user"))
        self.assertFalse(allowed("https://GITHUB.COM/settings", navigation=False))
        self.assertFalse(
            is_profile("https://github.com/notifications", "notifications")
        )
        self.assertFalse(allowed("https://github.githubassets.com/assets/fixture.css"))
        self.assertFalse(
            allowed("https://github.com@other.example.invalid/fixture-user")
        )

    def test_redirects_stay_in_the_requested_page_and_auth_scope(self):
        url = "https://github.com/session"
        self.assertTrue(
            allowed_redirect(
                url, "/fixture-user", 302, "POST", True, "fixture-user", True
            )
        )
        self.assertFalse(
            allowed_redirect(
                url, "/fixture-user", 307, "POST", True, "fixture-user", True
            )
        )
        self.assertFalse(
            allowed_redirect(
                url, "/settings/profile", 302, "POST", True, "fixture-user", True
            )
        )
        self.assertFalse(
            allowed_redirect(
                url, "//api.github.com/user", 302, "GET", True, "fixture-user", True
            )
        )
        self.assertFalse(
            allowed_request(
                "https://github.com/login?return_to=%2Fsettings",
                "GET",
                True,
                "fixture-user",
                True,
            )
        )

    def test_task_tunnel_refuses_unscoped_hosts_and_closes_listener(self):
        proxy = BrowserProxy(HOSTS)
        address = proxy.server_address
        try:
            with socket.create_connection(address, timeout=1) as connection:
                connection.sendall(
                    b"CONNECT nowhere.example.invalid:443 HTTP/1.1\r\n\r\n"
                )
                self.assertIn(b" 407 ", connection.recv(1024))
            with socket.create_connection(address, timeout=1) as connection:
                connection.sendall(
                    b"CONNECT nowhere.example.invalid:443 HTTP/1.1\r\nProxy-Authorization: "
                    + proxy.credential
                    + b"\r\n\r\n"
                )
                self.assertIn(b" 403 ", connection.recv(1024))
        finally:
            proxy.disable()
        with self.assertRaises(OSError):
            socket.create_connection(address, timeout=1)
