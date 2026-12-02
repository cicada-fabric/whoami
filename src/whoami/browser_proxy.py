"""A per-task HTTPS tunnel. The browser makes and validates every HTTPS request."""

import base64
import secrets
import select
import socket
from socketserver import StreamRequestHandler, ThreadingTCPServer
from threading import Event, Lock, Thread


class Tunnel(StreamRequestHandler):
    def handle(self):
        self.request.settimeout(5)
        try:
            self._handle()
        except (OSError, ValueError):
            return

    def _handle(self):
        address = self.rfile.readline(4097).decode("ascii").split()
        if len(address) != 3 or address[0] != "CONNECT":
            return
        headers = {}
        for _ in range(50):
            line = self.rfile.readline(4097)
            if line in (b"\r\n", b"\n"):
                break
            if not line or len(line) > 4096 or b":" not in line:
                return
            name, value = line.split(b":", 1)
            headers[name.lower()] = value.strip()
        else:
            return
        if not secrets.compare_digest(
            headers.get(b"proxy-authorization", b""), self.server.credential
        ):
            self.request.sendall(
                b'HTTP/1.1 407 Proxy Authentication Required\r\nProxy-Authenticate: Basic realm="Whoami"\r\n'
                b"Content-Length: 0\r\nConnection: close\r\n\r\n"
            )
            return
        host, separator, port = address[1].rpartition(":")
        if (
            not separator
            or port != "443"
            or host not in self.server.hosts
            or self.server.closed.is_set()
        ):
            self.request.sendall(b"HTTP/1.1 403 Forbidden\r\nConnection: close\r\n\r\n")
            return
        with socket.create_connection((host, 443), timeout=4) as peer:
            with self.server.guard:
                if self.server.closed.is_set():
                    return
                self.server.sockets.add(peer)
            try:
                self.request.sendall(b"HTTP/1.1 200 Connection Established\r\n\r\n")
                ports = {self.request: peer, peer: self.request}
                while not self.server.closed.is_set():
                    ready, _, _ = select.select(list(ports), [], [], 0.25)
                    for incoming in ready:
                        chunk = incoming.recv(32768)
                        if not chunk:
                            return
                        ports[incoming].sendall(chunk)
            finally:
                with self.server.guard:
                    self.server.sockets.discard(peer)

    def setup(self):
        super().setup()
        with self.server.guard:
            self.server.sockets.add(self.request)

    def finish(self):
        with self.server.guard:
            self.server.sockets.discard(self.request)
        super().finish()


class BrowserProxy(ThreadingTCPServer):
    daemon_threads = True
    block_on_close = False

    def __init__(self, hosts):
        self.hosts = hosts
        self.password = secrets.token_urlsafe(24)
        self.credential = b"Basic " + base64.b64encode(
            ("task:" + self.password).encode("ascii")
        )
        self.sockets = set()
        self.guard = Lock()
        self.closed = Event()
        super().__init__(("127.0.0.1", 0), Tunnel)
        Thread(
            target=self.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True
        ).start()

    def configuration(self):
        return {
            "server": f"http://127.0.0.1:{self.server_address[1]}",
            "username": "task",
            "password": self.password,
        }

    def handle_error(self, request, client_address):
        # Avoid emitting browser connection details to diagnostics.
        pass

    def disable(self):
        if self.closed.is_set():
            return
        self.closed.set()
        with self.guard:
            for connection in self.sockets:
                try:
                    connection.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass
        self.shutdown()
        self.server_close()
