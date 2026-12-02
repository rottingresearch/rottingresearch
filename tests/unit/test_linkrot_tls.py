from unittest.mock import Mock, patch

from linkrot import downloader

import linkrot_tls


def test_status_checks_use_verified_tls_context():
    response = Mock()
    response.getcode.return_value = 200

    with patch('linkrot.downloader.urlopen', return_value=response) as urlopen:
        assert linkrot_tls.get_status_code('https://example.com') == 200

    context = urlopen.call_args.kwargs['context']
    assert context.verify_mode == linkrot_tls.ssl.CERT_REQUIRED
    assert context.check_hostname


def test_pdf_downloads_use_verified_tls_context(tmp_path):
    response = Mock()
    response.getcode.return_value = 200
    response.read.return_value = b'%PDF'

    with patch('linkrot.downloader.urlopen', return_value=response) as urlopen:
        downloader.download_urls(
            ['https://example.com/paper.pdf'], str(tmp_path), verbose=False
        )

    assert urlopen.call_count == 2
    context = urlopen.call_args_list[0].kwargs['context']
    assert context.verify_mode == linkrot_tls.ssl.CERT_REQUIRED
    assert context.check_hostname
    assert 'context' not in urlopen.call_args_list[1].kwargs
