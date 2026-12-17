import os
import socket
import ssl
from unittest.mock import Mock, call, patch

import pytest

from safe_status import download_pdf_references, get_status_code
from tasks import sort_ref


def address(ip, port=80):
    family = socket.AF_INET6 if ":" in ip else socket.AF_INET
    return (family, socket.SOCK_STREAM, 0, "", (ip, port))


@pytest.mark.parametrize("url", [
    "http://127.0.0.1/",
    "http://10.0.0.1/",
    "http://169.254.169.254/",
    "http://[::1]/",
    "http://[::ffff:127.0.0.1]/",
    "http://[64:ff9b::a00:1]/",
    "http://[64:ff9b:1::a00:1]/",
    "http://[fec0::1]/",
    "http://224.0.0.1/",
])
def test_non_public_addresses_are_not_connected(url):
    with patch("safe_status.socket.socket") as make_socket:
        assert sort_ref({"reftype": "url", "ref": url})["check"] == [0]
        make_socket.assert_not_called()


@pytest.mark.parametrize("url", [
    "file:///etc/passwd",
    "ftp://example.com/",
    "http://user@example.com/",
    "http://example.com:6379/",
    "http://example.com:0/",
    "http://example.com\\@127.0.0.1/",
    "http://example.com/\r\nHeader:value",
    "http://[::1",
])
def test_invalid_urls_are_not_connected(url):
    with patch("safe_status.socket.socket") as make_socket:
        assert sort_ref({"reftype": "url", "ref": url})["check"] == [0]
        make_socket.assert_not_called()


def test_mixed_dns_answers_are_rejected():
    with patch("safe_status.socket.getaddrinfo", return_value=[
        address("93.184.216.34"), address("10.0.0.1")
    ]), patch("safe_status.socket.socket") as make_socket:
        assert sort_ref(
            {"reftype": "pdf", "ref": "example.com/a.pdf"})["check"] == [0]
        make_socket.assert_not_called()


def test_public_https_is_pinned_and_verifies_original_hostname():
    response = Mock(status=200)
    response.getheader.return_value = None
    with patch("safe_status.socket.getaddrinfo",
               return_value=[address("93.184.216.34", 443)]) as resolve, \
            patch("safe_status.socket.socket") as make_socket, \
            patch("safe_status.ssl.create_default_context") as context, \
            patch("safe_status.http.client.HTTPConnection") as connection:
        connection.return_value.getresponse.return_value = response
        assert get_status_code("https://example.com/path?q=1") == 200
        resolve.assert_called_once_with(
            "example.com", 443, type=socket.SOCK_STREAM)
        make_socket.return_value.connect.assert_called_once_with(
            ("93.184.216.34", 443))
        context.return_value.wrap_socket.assert_called_once_with(
            make_socket.return_value, server_hostname="example.com")
        assert context.return_value.minimum_version == ssl.TLSVersion.TLSv1_2
        connection.return_value.request.assert_called_once_with(
            "HEAD", "/path?q=1")
        connection.return_value.close.assert_called_once()


def test_redirect_to_private_address_is_blocked():
    response = Mock(status=302)
    response.getheader.return_value = "http://169.254.169.254/latest"
    with patch("safe_status.socket.getaddrinfo", side_effect=[
        [address("93.184.216.34")], [address("169.254.169.254")]
    ]) as resolve, patch("safe_status.socket.socket") as make_socket, \
            patch("safe_status.http.client.HTTPConnection") as connection:
        connection.return_value.getresponse.return_value = response
        assert sort_ref(
            {"reftype": "url", "ref": "http://example.com/"})["check"] == [0]
        assert resolve.call_count == 2
        make_socket.assert_called_once()


def test_public_relative_redirect_and_schemeless_url():
    redirect = Mock(status=302)
    redirect.getheader.return_value = "/next"
    success = Mock(status=200)
    success.getheader.return_value = None
    with patch("safe_status.socket.getaddrinfo",
               return_value=[address("93.184.216.34")]), \
            patch("safe_status.socket.socket"), \
            patch("safe_status.http.client.HTTPConnection") as connection:
        connection.return_value.getresponse.side_effect = [redirect, success]
        assert get_status_code("example.com/start") == 200
        assert connection.return_value.request.call_args_list == [
            call("HEAD", "/start"), call("HEAD", "/next")]


def test_redirect_limit():
    response = Mock(status=302)
    response.getheader.return_value = "/again"
    with patch("safe_status.socket.getaddrinfo",
               return_value=[address("93.184.216.34")]), \
            patch("safe_status.socket.socket"), \
            patch("safe_status.http.client.HTTPConnection") as connection:
        connection.return_value.getresponse.return_value = response
        with pytest.raises(ValueError, match="Too many redirects"):
            get_status_code("http://example.com/")
        assert connection.return_value.request.call_count == 6


def test_pdf_download_rejects_non_public_addresses(tmp_path):
    with patch("safe_status.socket.getaddrinfo",
               return_value=[address("127.0.0.1")]), \
            patch("safe_status.socket.socket") as make_socket:
        download_pdf_references(
            ["http://127.0.0.1/internal.pdf"], str(tmp_path))
        make_socket.assert_not_called()
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("ip", [
    "64:ff9b::a00:1",
    "64:ff9b:1::a00:1",
    "fec0::1",
])
def test_pdf_download_rejects_restricted_ipv6_destinations(tmp_path, ip):
    with patch("safe_status.socket.getaddrinfo",
               return_value=[address(ip)]), \
            patch("safe_status.socket.socket") as make_socket:
        download_pdf_references(
            [f"http://[{ip}]/internal.pdf"], str(tmp_path))
        make_socket.assert_not_called()
    assert list(tmp_path.iterdir()) == []


def test_pdf_download_rejects_redirect_to_non_public_address(tmp_path):
    response = Mock(status=302)
    response.getheader.side_effect = lambda name: (
        "http://169.254.169.254/latest" if name == "Location" else None)
    with patch("safe_status.socket.getaddrinfo", side_effect=[
        [address("93.184.216.34")], [address("169.254.169.254")]
    ]) as resolve, patch("safe_status.socket.socket") as make_socket, \
            patch("safe_status.http.client.HTTPConnection") as connection:
        connection.return_value.getresponse.return_value = response
        download_pdf_references(
            ["http://example.com/reference.pdf"], str(tmp_path))
        assert resolve.call_count == 2
        make_socket.assert_called_once()
    assert list(tmp_path.iterdir()) == []


def test_pdf_download_rejects_oversized_response(tmp_path):
    response = Mock(status=200)
    response.getheader.side_effect = lambda name: (
        str(1025) if name == "Content-Length" else None)
    with patch("safe_status.MAX_REFERENCE_SIZE", 1024), \
            patch("safe_status.socket.getaddrinfo",
               return_value=[address("93.184.216.34")]), \
            patch("safe_status.socket.socket"), \
            patch("safe_status.http.client.HTTPConnection") as connection:
        connection.return_value.getresponse.return_value = response
        download_pdf_references(
            ["http://example.com/reference.pdf"], str(tmp_path))
        response.read.assert_not_called()
    assert list(tmp_path.iterdir()) == []


def test_pdf_download_saves_response_body(tmp_path):
    response = Mock(status=200)
    response.getheader.return_value = None
    response.read1.side_effect = [b"pdf", b""]
    with patch("safe_status.socket.getaddrinfo",
               return_value=[address("93.184.216.34")]), \
            patch("safe_status.socket.socket"), \
            patch("safe_status.http.client.HTTPConnection") as connection:
        connection.return_value.getresponse.return_value = response
        download_pdf_references(
            ["http://example.com/reference.pdf"], str(tmp_path))

    assert (tmp_path / "1-reference.pdf").read_bytes() == b"pdf"


def test_pdf_download_caps_reference_count(tmp_path):
    with patch("safe_status.MAX_REFERENCED_PDFS", 2), \
            patch("safe_status._download_public_url", return_value=b"pdf"):
        download_pdf_references([
            "http://example.com/one.pdf",
            "http://example.com/two.pdf",
            "http://example.com/three.pdf",
        ], str(tmp_path))

    assert len(os.listdir(tmp_path)) == 2


def test_pdf_download_respects_total_time_limit(tmp_path):
    with patch("safe_status.MAX_REFERENCE_DOWNLOAD_TIME", 0), \
            patch("safe_status.socket.getaddrinfo") as resolve:
        download_pdf_references(
            ["http://example.com/reference.pdf"], str(tmp_path))

    resolve.assert_not_called()
    assert list(tmp_path.iterdir()) == []
