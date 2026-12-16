#!/usr/bin/env python3
"""Check an assembled Linux Caddy using local TLS and synthetic Agent decisions.

Run with Python 3 and OpenSSL installed. The fixture never contacts an external
host. It deliberately keeps the proxy's loopback destination restriction intact.
"""

import argparse
import base64
import http.client
import json
import os
from pathlib import Path
import secrets
import socket
import ssl
import subprocess
import tempfile
import threading
import time


class AgentFixture:
    def __init__(self, path, mode, password, unavailable):
        self.path = path
        self.mode = mode
        self.password = password
        self.unavailable = unavailable
        self.decisions = []
        self.failure = False
        self.listener = socket.socket(socket.AF_UNIX)
        self.listener.bind(str(path))
        path.chmod(0o600)
        self.listener.listen(8)
        self.listener.settimeout(0.1)
        self.stopped = threading.Event()
        self.thread = threading.Thread(target=self.serve, daemon=True)
        self.thread.start()

    def serve(self):
        while not self.stopped.is_set():
            try:
                connection, _ = self.listener.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            with connection:
                connection.settimeout(2)
                try:
                    frame = bytearray()
                    while b"\n" not in frame and len(frame) <= 8192:
                        part = connection.recv(8192 - len(frame) + 1)
                        if not part:
                            raise ValueError("incomplete Agent frame")
                        frame.extend(part)
                    request = json.loads(frame)
                    if set(request) != {"version", "mode", "username", "password"}:
                        raise ValueError("unexpected Agent fields")
                    if request["version"] != 1 or request["mode"] != self.mode:
                        raise ValueError("unexpected Agent protocol")
                    if request["username"] != "fixture":
                        decision = "deny"
                    elif request["password"] == self.password:
                        decision = "allow"
                    elif request["password"] == self.unavailable:
                        decision = "unavailable"
                    else:
                        decision = "deny"
                    self.decisions.append(decision)
                    connection.sendall((decision + "\n").encode())
                except (OSError, ValueError, TypeError):
                    self.failure = True

    def close(self):
        self.stopped.set()
        self.listener.close()
        self.thread.join(timeout=3)
        if self.thread.is_alive():
            raise RuntimeError("Agent fixture did not stop")


class TLSConnection(http.client.HTTPSConnection):
    def __init__(self, port, server_name, context):
        super().__init__("127.0.0.1", port, timeout=4, context=context)
        self.server_name = server_name

    def connect(self):
        raw = socket.create_connection(("127.0.0.1", self.port), timeout=self.timeout)
        try:
            self.sock = self._context.wrap_socket(raw, server_hostname=self.server_name)
        except BaseException:
            raw.close()
            raise


def require(condition, reason):
    if not condition:
        raise RuntimeError(reason)


def free_port():
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        return listener.getsockname()[1]


def credentials(password):
    return "Basic " + base64.b64encode(("fixture:" + password).encode()).decode()


def request(port, name, context, method="GET", target="/", password=None, proxy=False):
    headers = {"Host": name, "Connection": "close"}
    if password is not None:
        headers["Proxy-Authorization" if proxy else "Authorization"] = credentials(password)
    if not proxy:
        headers["Proxy-Authorization"] = credentials("strip-this-fixture")
    connection = TLSConnection(port, name, context)
    try:
        connection.request(method, target, headers=headers)
        response = connection.getresponse()
        headers = {name.lower(): value for name, value in response.getheaders()}
        return response.status, headers, response.read(4096)
    finally:
        connection.close()


def wait_ready(process, port, name, context):
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        require(process.poll() is None, "Caddy exited before the TLS fixture was ready")
        try:
            return request(port, name, context)
        except (OSError, http.client.HTTPException):
            time.sleep(0.05)
    raise RuntimeError("Caddy TLS fixture did not become ready")


def run(binary):
    require(os.name == "posix" and Path("/proc/self").exists(), "this smoke test requires Linux")
    with tempfile.TemporaryDirectory(prefix="caddy-auth-", dir="/tmp") as temporary:
        root = Path(temporary)
        directory = root / "secrethub-credentials"
        directory.mkdir(mode=0o700)
        password = secrets.token_urlsafe(24)
        unavailable = secrets.token_urlsafe(24)
        agents = []
        process = None
        try:
            for mode in ("basic", "proxy"):
                agents.append(AgentFixture(directory / (mode + ".sock"), mode, password, unavailable))
            certificate, key = root / "cert.pem", root / "key.pem"
            generated = subprocess.run(
                ["openssl", "req", "-x509", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:P-256",
                 "-nodes", "-days", "1", "-subj", "/CN=basic.example.test",
                 "-addext", "subjectAltName=DNS:basic.example.test,DNS:proxy.example.test,DNS:other.example.test",
                 "-keyout", str(key), "-out", str(certificate)],
                capture_output=True, timeout=15,
            )
            require(generated.returncode == 0, "could not generate local TLS fixture")
            basic_port = free_port()
            proxy_port = free_port()
            while proxy_port == basic_port:
                proxy_port = free_port()
            config = root / "Caddyfile"
            config.write_text("""{
    admin off
    persist_config off
    auto_https off
    servers {
        protocols h1
    }
}
https://:%d {
    bind 127.0.0.1
    tls %s %s
    route {
        secrethub_http_auth {
            mode basic
            socket %s
            realm fixture
            timeout 2s
        }
        respond "{http.request.header.Authorization}|{http.request.header.Proxy-Authorization}"
    }
}
https://:%d {
    bind 127.0.0.1
    tls %s %s
    route {
        forward_proxy proxy.example.test {
            protocols h1
            ports 80
            secrethub_auth {
                socket %s
                realm fixture
                timeout 2s
            }
        }
        respond "OTHER-SNI" 418
    }
}
""" % (basic_port, certificate, key, directory / "basic.sock",
       proxy_port, certificate, key, directory / "proxy.sock"))
            environment = dict(os.environ, XDG_CONFIG_HOME=str(root / "config"),
                               XDG_DATA_HOME=str(root / "data"))
            adapted = subprocess.run(
                [binary, "adapt", "--adapter", "caddyfile", "--config", str(config)],
                env=environment, capture_output=True, timeout=15,
            )
            require(adapted.returncode == 0, "assembled Caddy could not adapt authentication configuration")
            parsed = json.loads(adapted.stdout)
            encoded = json.dumps(parsed)
            require('"secrethub_auth"' in encoded and '"secrethub_http_auth"' in encoded,
                    "adapted configuration omitted SecretHub authentication")
            context = ssl.create_default_context(cafile=str(certificate))
            context.set_alpn_protocols(["http/1.1"])
            with (root / "caddy.log").open("wb") as log:
                process = subprocess.Popen(
                    [binary, "run", "--adapter", "caddyfile", "--config", str(config)],
                    env=environment, stdin=subprocess.DEVNULL, stdout=log, stderr=log,
                )
                status, headers, _ = wait_ready(process, basic_port, "basic.example.test", context)
                require(status == 401 and headers.get("www-authenticate", "").startswith("Basic "),
                        "Basic authentication did not challenge missing credentials")
                require(agents[0].decisions == [], "missing Basic credentials reached the Agent")
                for supplied, expected in (("wrong", 401), (password, 200), (unavailable, 503)):
                    status, headers, body = request(basic_port, "basic.example.test", context, password=supplied)
                    require(status == expected, "Basic authentication returned an unexpected status")
                    if expected == 200:
                        require(body == b"|", "Basic authentication did not strip both credential headers")
                wait_ready(process, proxy_port, "other.example.test", context)
                require(agents[1].decisions == [], "another TLS SNI reached proxy authentication")
                status, _, body = request(proxy_port, "other.example.test", context)
                require(status == 418 and body == b"OTHER-SNI", "proxy changed another TLS SNI route")
                for method, target in (("GET", "http://127.0.0.1:80/"), ("CONNECT", "127.0.0.1:80")):
                    for supplied, expected in ((None, 407), ("wrong", 407), (unavailable, 503), (password, 403)):
                        status, headers, _ = request(proxy_port, "proxy.example.test", context,
                                                     method, target, supplied, proxy=True)
                        require(status == expected, "delegated proxy authentication returned an unexpected status")
                        if expected == 407:
                            require(headers.get("proxy-authenticate", "").startswith("Basic "),
                                    "proxy authentication did not send its challenge")
                require(agents[0].decisions == ["deny", "allow", "unavailable"],
                        "unexpected Basic Agent decisions")
                require(agents[1].decisions == ["deny", "unavailable", "allow"] * 2,
                        "unexpected proxy Agent decisions")
                require(not any(agent.failure for agent in agents), "invalid Agent protocol exchange")
        finally:
            if process is not None and process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=8)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=5)
            for agent in agents:
                agent.close()
    print("Caddy SecretHub authentication smoke passed over local TLS")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=lambda value: str(Path(value).resolve()))
    args = parser.parse_args()
    os.umask(0o077)
    try:
        run(args.binary)
    except (OSError, ValueError, RuntimeError, http.client.HTTPException, subprocess.TimeoutExpired) as error:
        # Captured Caddy logs and fixture requests may contain credentials.
        # Report only our fixed diagnostics or the exception type.
        reason = str(error) if isinstance(error, RuntimeError) else type(error).__name__
        parser.exit(1, "Caddy SecretHub authentication smoke failed: " + reason + "\n")
