import http.client
import ipaddress
import os
import socket
import ssl
import time
from threading import Timer
from urllib.parse import quote, unquote, urljoin, urlsplit


MAX_REFERENCED_PDFS = 20
MAX_REFERENCE_SIZE = 10 * 1024 * 1024
MAX_REFERENCE_TOTAL_SIZE = 25 * 1024 * 1024
MAX_REFERENCE_DOWNLOAD_TIME = 30
IPV6_RESTRICTED_PREFIXES = (
    ipaddress.ip_network("64:ff9b::/96"),
    ipaddress.ip_network("64:ff9b:1::/48"),
    ipaddress.ip_network("fec0::/10"),
)


def _is_public_address(ip):
    return (ip.is_global and not ip.is_multicast
            and not (ip.version == 6 and (
                ip.is_private or ip.is_reserved or ip.ipv4_mapped
                or ip.sixtofour or ip.teredo
                or any(ip in prefix for prefix in IPV6_RESTRICTED_PREFIXES)
            )))


def _remaining_time(deadline):
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise TimeoutError("PDF reference download timed out")
    return remaining


def _download_public_url(url, deadline, max_size):
    if "://" not in url:
        url = "https://" + url

    for _ in range(6):
        _remaining_time(deadline)
        if (len(url) > 2048
                or any(ord(char) <= 32 or ord(char) == 127 for char in url)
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
        _remaining_time(deadline)
        if not addresses:
            raise ValueError("No addresses found")
        for family, _, _, _, address in addresses:
            ip = ipaddress.ip_address(address[0])
            if not _is_public_address(ip):
                raise ValueError("Non-public address")

        family, socktype, proto, _, address = addresses[0]
        sock = socket.socket(family, socktype, proto)
        socket_holder = [sock]

        def interrupt_request():
            try:
                socket_holder[0].shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            try:
                socket_holder[0].close()
            except OSError:
                pass

        timer = Timer(_remaining_time(deadline), interrupt_request)
        timer.daemon = True
        timer.start()
        connection = None
        try:
            sock.settimeout(_remaining_time(deadline))
            sock.connect(address)
            sock.settimeout(_remaining_time(deadline))
            if parsed.scheme == "https":
                context = ssl.create_default_context()
                context.minimum_version = ssl.TLSVersion.TLSv1_2
                sock = context.wrap_socket(
                    sock, server_hostname=host, do_handshake_on_connect=False)
                socket_holder[0] = sock
                sock.settimeout(_remaining_time(deadline))
                sock.do_handshake()

            connection_host = "[" + host + "]" if ":" in host else host
            connection = http.client.HTTPConnection(
                connection_host, port, timeout=_remaining_time(deadline))
            connection.sock = sock
            target = quote(parsed.path or "/", safe="/%:@!$&'()*+,;=-._~")
            if parsed.query:
                target += "?" + quote(parsed.query,
                                      safe="/%?:@!$&'()*+,;=-._~")
            connection.sock.settimeout(_remaining_time(deadline))
            connection.request(
                "GET", target, headers={"Connection": "close"})
            connection.sock.settimeout(_remaining_time(deadline))
            response = connection.getresponse()
            status = response.status
            location = response.getheader("Location")

            if status in (301, 302, 303, 307, 308) and location:
                url = urljoin(url, location)
                continue
            if status != 200:
                return None

            content_length = response.getheader("Content-Length")
            if content_length is not None:
                if int(content_length) > max_size:
                    return None

            content = bytearray()
            while True:
                connection.sock.settimeout(_remaining_time(deadline))
                chunk = response.read1(
                    min(65536, max_size + 1 - len(content)))
                if not chunk:
                    return bytes(content)
                content.extend(chunk)
                if len(content) > max_size:
                    return None
        finally:
            timer.cancel()
            if connection is not None:
                connection.close()
            else:
                sock.close()
    raise ValueError("Too many redirects")


def download_pdf_references(urls, output_directory):
    deadline = time.monotonic() + MAX_REFERENCE_DOWNLOAD_TIME
    total_size = 0
    seen = set()

    for index, url in enumerate(urls):
        if url in seen:
            continue
        seen.add(url)
        if len(seen) > MAX_REFERENCED_PDFS:
            break
        if total_size >= MAX_REFERENCE_TOTAL_SIZE:
            break

        max_size = min(
            MAX_REFERENCE_SIZE, MAX_REFERENCE_TOTAL_SIZE - total_size)
        try:
            content = _download_public_url(url, deadline, max_size)
        except Exception:
            continue
        if content is None:
            continue

        parsed = urlsplit(url if "://" in url else "https://" + url)
        filename = os.path.basename(unquote(parsed.path))
        filename = "".join(
            char for char in filename if char.isalnum() or char in "._-")
        filename = filename[:120] or f"reference-{index + 1}.pdf"
        os.makedirs(output_directory, exist_ok=True)
        with open(os.path.join(output_directory, f"{index + 1}-{filename}"),
                  "wb") as downloaded_pdf:
            downloaded_pdf.write(content)
        total_size += len(content)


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
            if not _is_public_address(ip):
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
