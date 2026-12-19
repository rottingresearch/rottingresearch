import http.client
import ipaddress
import socket
import ssl
from urllib.parse import quote, urljoin, urlsplit


def get_status_code(url):
    if "://" not in url:
        url = "http://" + url

    for _ in range(6):
        if (any(ord(char) <= 32 or ord(char) == 127 for char in url)
                or "\\" in url):
            raise ValueError("Invalid URL")
        parsed = urlsplit(url)
        if (parsed.scheme not in ("http", "https") or not parsed.hostname
                or parsed.username is not None or parsed.password is not None):
            raise ValueError("Invalid URL")
        host = parsed.hostname.encode("idna").decode("ascii")
        port = parsed.port
        if port is None:
            port = 443 if parsed.scheme == "https" else 80
        if port not in (80, 443):
            raise ValueError("Unsupported port")

        addresses = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
        if not addresses:
            raise ValueError("No addresses found")
        for family, socktype, proto, _, address in addresses:
            ip = ipaddress.ip_address(address[0])
            if (not ip.is_global or ip.is_multicast
                    or (ip.version == 6
                        and (ip.ipv4_mapped or ip.sixtofour or ip.teredo))):
                raise ValueError("Non-public address")

        family, socktype, proto, _, address = addresses[0]
        sock = socket.socket(family, socktype, proto)
        connection = None
        try:
            sock.settimeout(10)
            sock.connect(address)
            if parsed.scheme == "https":
                context = ssl.create_default_context()
                context.minimum_version = ssl.TLSVersion.TLSv1_2
                sock = context.wrap_socket(sock, server_hostname=host)
            connection_host = "[" + host + "]" if ":" in host else host
            connection = http.client.HTTPConnection(
                connection_host, port, timeout=10)
            connection.sock = sock
            target = quote(parsed.path or "/", safe="/%:@!$&'()*+,;=-._~")
            if parsed.query:
                target += "?" + quote(parsed.query,
                                      safe="/%?:@!$&'()*+,;=-._~")
            connection.request("HEAD", target)
            response = connection.getresponse()
            status = response.status
            location = response.getheader("Location")
        finally:
            if connection is not None:
                connection.close()
            else:
                sock.close()

        if status not in (301, 302, 303, 307, 308) or not location:
            return status
        url = urljoin(url, location)
    raise ValueError("Too many redirects")
