from unittest.mock import patch, Mock
from io import BytesIO
import os
import time
from urllib.parse import urlparse
import pytest
from flask import session
import pytest
import requests
from app import app, allowed_file, validateCaptcha, pdfdata
from tasks import TASK_TIME_LIMIT_SECONDS


class TestCeleryConfig:
    def test_task_time_limit_is_configured(self):
        assert app.config['CELERY']['task_time_limit'] == \
            TASK_TIME_LIMIT_SECONDS


class TestAllowedFile:
    """Test the allowed_file function."""

    def test_allowed_file_valid_pdf(self):
        """Test that PDF files are allowed."""
        assert allowed_file('test.pdf') is True
        assert allowed_file('document.PDF') is True

    def test_allowed_file_invalid_extension(self):
        """Test that non-PDF files are not allowed."""
        assert allowed_file('test.txt') is False
        assert allowed_file('document.doc') is False
        assert allowed_file('image.jpg') is False

    def test_allowed_file_no_extension(self):
        """Test that files without extensions are not allowed."""
        assert allowed_file('test') is False

    def test_allowed_file_empty_string(self):
        """Test that empty filename is not allowed."""
        assert allowed_file('') is False


class TestRoutes:
    """Test Flask route handlers."""

    def test_security_headers(self, client):
        response = client.get('/about')

        assert response.headers['X-Frame-Options'] == 'DENY'
        assert response.headers['X-Content-Type-Options'] == 'nosniff'
        assert "default-src 'self'" in response.headers[
            'Content-Security-Policy']
        assert response.headers.get('Strict-Transport-Security') is None

    def test_hsts_enabled_in_production(self, client, monkeypatch):
        monkeypatch.setitem(app.config, 'ENV', 'PROD')

        response = client.get('/about')

        assert response.headers['Strict-Transport-Security'] == (
            'max-age=31536000; includeSubDomains'
        )

    def test_upload_form_get(self, client):
        """Test GET request to upload form."""
        response = client.get('/')
        assert response.status_code == 200
        assert b'upload.html' in response.data or b'captcha' in response.data

    def test_upload_form_shows_captcha_in_dev(self, client, monkeypatch):
        """Development mode must not hide the captcha widget."""
        monkeypatch.setitem(app.config, 'ENV', 'DEV')
        response = client.get('/')
        assert b'display:block;' in response.data
        assert b'data-sitekey="test-key"' in response.data

    def test_about_page(self, client):
        """Test about page."""
        response = client.get('/about')
        assert response.status_code == 200

    def test_projects_page(self, client):
        """Test projects page."""
        response = client.get('/projects')
        assert response.status_code == 200

    def test_practices_page(self, client):
        """Test best practices page."""
        response = client.get('/best-practices')
        assert response.status_code == 200

    def test_research_page(self, client):
        """Test research page."""
        response = client.get('/research')
        assert response.status_code == 200

    def test_story_page_missing_template(self, client):
        """Test the unavailable story page returns a not found response."""
        response = client.get('/story')
        assert response.status_code == 404

    def test_contact_page_missing_template(self, client):
        """Test the unavailable contact page returns a not found response."""
        response = client.get('/contact')
        assert response.status_code == 404

    def test_policies_page(self, client):
        """Test policies page."""
        response = client.get('/policies')
        assert response.status_code == 200

    def test_contribute_page(self, client):
        """Test contribute page."""
        response = client.get('/contribute')
        assert response.status_code == 200

    def test_404_handler(self, client):
        """Test 404 error handler."""
        response = client.get('/nonexistent-page')
        assert response.status_code == 404


class TestSecurityHeaders:
    @pytest.mark.parametrize('method,path,status', [
        ('get', '/', 200),
        ('post', '/', 200),
        ('get', '/static/css/style.css', 200),
        ('get', '/check', 400),
        ('get', '/nonexistent-page', 404),
    ])
    def test_security_headers_on_responses(self, client, method, path, status):
        response = getattr(client, method)(path)

        assert response.status_code == status
        assert response.headers['X-Frame-Options'] == 'DENY'
        assert response.headers['X-Content-Type-Options'] == 'nosniff'
        assert response.headers['Referrer-Policy'] == (
            'strict-origin-when-cross-origin'
        )
        assert response.headers['Permissions-Policy'] == (
            'camera=(), microphone=(), geolocation=()')
        directives = {
            parts[0]: set(parts[1:])
            for directive in response.headers[
                'Content-Security-Policy'].split(';')
            if (parts := directive.split())
        }
        assert directives['default-src'] == {"'self'"}
        assert directives['frame-ancestors'] == {"'none'"}
        assert directives['object-src'] == {"'none'"}
        assert directives['base-uri'] == {"'self'"}
        assert directives['form-action'] == {"'self'"}
        assert {
            "'self'", "'unsafe-inline'", 'https://www.google.com',
            'https://www.gstatic.com', 'https://www.googletagmanager.com',
            'https://cdnjs.cloudflare.com', 'https://ajax.googleapis.com'
        } <= directives['script-src']
        assert directives['frame-src'] == {
            'https://www.google.com/recaptcha/',
            'https://recaptcha.google.com/recaptcha/'
        }
        assert {'https://fonts.googleapis.com', 'https://cdn.jsdelivr.net',
                'https://cdnjs.cloudflare.com'} <= directives['style-src']
        img_src_hosts = {
            parsed.hostname
            for src in directives['img-src']
            if (parsed := urlparse(src)).hostname
        }
        assert 'opencollective.com' in img_src_hosts


class TestUploadPDF:
    """Test PDF upload functionality."""

    def test_upload_no_file(self, client):
        """Test upload without file."""
        response = client.post('/', data={})
        assert response.status_code == 200
        # Should return to upload form

    def test_upload_empty_filename(self, client):
        """Test upload with empty filename."""
        data = {'file': (BytesIO(b''), '')}
        response = client.post('/', data=data)
        assert response.status_code == 200

    def test_upload_invalid_file_extension(self, client):
        """Test upload with invalid file extension."""
        data = {
            'file': (BytesIO(b'test content'), 'test.txt'),
            'g-recaptcha-response': 'test'
        }
        response = client.post('/', data=data)
        assert response.status_code == 200
        # Should return error for invalid file type

    @patch('app.validateCaptcha')
    @patch('app.pdfdata')
    def test_upload_valid_pdf(self, mock_pdfdata, mock_captcha, client,
                              sample_pdf_file):
        """Test successful PDF upload."""
        mock_captcha.return_value = True
        mock_pdfdata.return_value = ({}, [], [], [], [], 'task_id_123')

        with open(sample_pdf_file, 'rb') as f:
            data = {
                'file': (f, 'test.pdf'),
                'g-recaptcha-response': 'test'
            }
            response = client.post('/', data=data)

        assert response.status_code == 200
        mock_captcha.assert_called_once()
        mock_pdfdata.assert_called_once()

    @patch('app.linkrot.linkrot')
    @patch('app.validateCaptcha', return_value=True)
    @patch('app.pdfdata', return_value=({}, [], [], [], [], 'task_id_123'))
    def test_upload_replaces_inherited_session(self, mock_pdfdata,
                                               mock_captcha, mock_linkrot,
                                               client):
        with client.session_transaction() as sess:
            sess['inherited'] = 'old value'
        old_cookie = client.get_cookie('session').value

        response = client.post('/', data={
            'file': (BytesIO(b'%PDF'), 'test.pdf'),
        })
        assert response.status_code == 200
        first_cookie = client.get_cookie('session').value
        assert first_cookie != old_cookie
        with client.session_transaction() as sess:
            assert set(sess) == {'file', 'upload_id', 'upload_timestamp', 'type'}
            first_upload_id = sess['upload_id']

        replay_client = app.test_client()
        replay_client.set_cookie('session', old_cookie)
        assert replay_client.get('/downloadpdf').status_code == 400
        response = replay_client.post('/', data={
            'file': (BytesIO(b'%PDF'), 'test.pdf'),
        })
        assert response.status_code == 200
        assert replay_client.get_cookie('session').value != first_cookie
        with replay_client.session_transaction() as sess:
            assert sess['upload_id'] != first_upload_id

        assert client.get('/downloadpdf').status_code == 200
        mock_linkrot.assert_called_once()

    @patch('app.validateCaptcha', return_value=False)
    def test_rejected_upload_preserves_session(self, mock_captcha, client):
        with client.session_transaction() as sess:
            sess['existing'] = 'value'
        old_cookie = client.get_cookie('session').value

        response = client.post('/', data={
            'file': (BytesIO(b'%PDF'), 'test.pdf'),
        })
        assert response.status_code == 200
        assert client.get_cookie('session').value == old_cookie
        with client.session_transaction() as sess:
            assert sess['existing'] == 'value'

    @patch('app.validateCaptcha')
    def test_upload_invalid_captcha(self, mock_captcha, client,
                                    sample_pdf_file):
        """Test upload with invalid captcha."""
        mock_captcha.return_value = False

        with open(sample_pdf_file, 'rb') as f:
            data = {
                'file': (f, 'test.pdf'),
                'g-recaptcha-response': 'invalid'
            }
            response = client.post('/', data=data)

        assert response.status_code == 200
        mock_captcha.assert_called_once()

    @pytest.mark.parametrize('captcha_response', ['', 'invalid'])
    @patch('app.pdfdata_task.delay')
    @patch('app.requests.post')
    def test_upload_rejects_unverified_captcha(
            self, mock_post, mock_task, client, sample_pdf_file,
            monkeypatch, captcha_response):
        """Development uploads must pass captcha before saving or queuing."""
        monkeypatch.setitem(app.config, 'ENV', 'DEV')
        mock_post.return_value.json.return_value = {'success': False}
        with open(sample_pdf_file, 'rb') as f:
            response = client.post('/', data={
                'file': (f, 'test.pdf'),
                'g-recaptcha-response': captcha_response,
            })

        assert response.status_code == 200
        assert b'reCAPTCHA verification failed!' in response.data
        assert os.listdir(app.config['UPLOAD_FOLDER']) == []
        mock_task.assert_not_called()
        if captcha_response:
            mock_post.assert_called_once()
        else:
            mock_post.assert_not_called()


class TestValidateCaptcha:
    """Test captcha validation."""

    @pytest.mark.parametrize('env', ['DEV', 'PROD', 'TEST', None, ''])
    @pytest.mark.parametrize('response,secret', [
        ('', 'test_secret'), ('response', None), ('response', ''),
    ])
    @patch('requests.post')
    def test_validate_captcha_missing_credentials(
            self, mock_post, monkeypatch, env, response, secret):
        """Missing responses or secrets fail closed in every environment."""
        monkeypatch.setitem(app.config, 'ENV', env)
        monkeypatch.setitem(app.config, 'CAPTCHA_SECRET_KEY', secret)
        assert validateCaptcha(response) is False
        mock_post.assert_not_called()

    @pytest.mark.parametrize('env', ['DEV', 'PROD', 'TEST', None, ''])
    @patch('requests.post')
    def test_validate_captcha_success(self, mock_post, monkeypatch, env):
        """Successful verification is required in every environment."""
        monkeypatch.setitem(app.config, 'ENV', env)
        monkeypatch.setitem(app.config, 'CAPTCHA_SECRET_KEY', 'test_secret')
        mock_post.return_value.json.return_value = {'success': True}

        result = validateCaptcha('valid_response&secret=other+value')
        assert result is True
        mock_post.assert_called_once_with(
            'https://www.google.com/recaptcha/api/siteverify',
            data={'secret': 'test_secret',
                  'response': 'valid_response&secret=other+value'},
            timeout=5,
        )

    @pytest.mark.parametrize('env', ['DEV', 'PROD', 'TEST', None, ''])
    @patch('requests.post')
    def test_validate_captcha_failure(self, mock_post, monkeypatch, env):
        """Failed verification rejects uploads in every environment."""
        monkeypatch.setitem(app.config, 'ENV', env)
        monkeypatch.setitem(app.config, 'CAPTCHA_SECRET_KEY', 'test_secret')
        mock_post.return_value.json.return_value = {'success': False}

        result = validateCaptcha('invalid_response')
        assert result is False

    @pytest.mark.parametrize('env', ['DEV', 'PROD', 'TEST', None, ''])
    @patch('requests.post')
    def test_validate_captcha_request_failure(
            self, mock_post, monkeypatch, env):
        """Test that network errors fail captcha validation."""
        monkeypatch.setitem(app.config, 'ENV', env)
        monkeypatch.setitem(app.config, 'CAPTCHA_SECRET_KEY', 'test_secret')
        mock_post.side_effect = requests.Timeout

        assert validateCaptcha('response') is False


class TestPDFData:
    """Test PDF data processing."""

    @patch('app.pdfdata_task.delay')
    def test_pdfdata(self, mock_task, client):
        """Test pdfdata function."""
        mock_task.return_value = 'task_id_123'

        with client.application.test_request_context():
            metadata, pdfs, urls, arxiv, doi, task_id = pdfdata(
                '/test/path.pdf')

            assert metadata == {}
            assert pdfs == []
            assert urls == []
            assert arxiv == []
            assert doi == []
            assert task_id == 'task_id_123'
            assert 'path' not in session


class TestCheckRoute:
    """Test URL checking functionality."""

    @patch('app.get_status_code')
    @patch('app.sanitize_url')
    def test_check_url_missing(self, mock_sanitize, mock_status, client):
        """Test URL status checking without the required URL parameter."""
        response = client.get('/check')

        assert response.status_code == 400
        mock_sanitize.assert_not_called()
        mock_status.assert_not_called()

    @patch('app.sanitize_url')
    @patch('app.get_status_code')
    def test_check_url(self, mock_status, mock_sanitize, client):
        """Test URL status checking."""
        mock_sanitize.return_value = 'https://example.com'
        mock_status.return_value = 200

        response = client.get('/check?url=example.com')
        assert response.status_code == 200
        assert response.data == b'200'

        mock_sanitize.assert_called_once_with('example.com')
        mock_status.assert_called_once_with('https://example.com')


class TestTaskResult:
    """Test task result endpoint."""

    @patch('app.AsyncResult')
    def test_task_result_ready(self, mock_result, client):
        """Test task result when ready."""
        mock_result_instance = Mock()
        mock_result_instance.ready.return_value = True
        mock_result_instance.successful.return_value = True
        mock_result_instance.result = {'test': 'data'}
        mock_result.return_value = mock_result_instance

        response = client.get('/result/task_id_123')
        assert response.status_code == 200

        result_data = response.get_json()
        assert result_data['ready'] is True
        assert result_data['successful'] is True
        assert result_data['value'] == {'test': 'data'}

    @patch('app.AsyncResult')
    def test_task_result_not_ready(self, mock_result, client):
        """Test task result when not ready."""
        mock_result_instance = Mock()
        mock_result_instance.ready.return_value = False
        mock_result_instance.successful.return_value = False
        mock_result_instance.result = None
        mock_result.return_value = mock_result_instance

        response = client.get('/result/task_id_123')
        assert response.status_code == 200

        result_data = response.get_json()
        assert result_data['ready'] is False
        assert result_data['successful'] is False
        assert result_data['value'] is None


class TestDownloadPDF:
    """Test PDF download functionality."""

    @patch('app.linkrot.linkrot')
    @patch('app.shutil.make_archive')
    @patch('app.os.mkdir')
    @patch('app.os.remove')
    @patch('app.shutil.rmtree')
    @patch('app.send_from_directory')
    def test_download_pdf(self, mock_send, mock_rmtree, mock_remove,
                          mock_mkdir, mock_archive, mock_linkrot, client):
        """Test PDF download functionality."""
        mock_linkrot_instance = Mock()
        mock_linkrot.return_value = mock_linkrot_instance
        mock_send.return_value = 'file_response'

        with client.session_transaction() as sess:
            sess['file'] = 'test'
            sess['upload_id'] = 'a' * 32
            sess['upload_timestamp'] = time.time()
            sess['path'] = '/etc/passwd'
            sess['type'] = 'file'
        pdf_path = os.path.join(app.config['UPLOAD_FOLDER'], 'a' * 32 + '.pdf')
        with open(pdf_path, 'wb') as pdf:
            pdf.write(b'%PDF')

        client.get('/downloadpdf')

        mock_linkrot.assert_called_once_with(
            os.path.join(app.config['UPLOAD_FOLDER'], 'a' * 32 + '.pdf'))
        mock_linkrot_instance.download_pdfs.assert_called_once()
        mock_archive.assert_called_once()
        mock_mkdir.assert_called_once()
        assert mock_remove.call_count == 2
        mock_rmtree.assert_called_once()

    def test_download_rejects_missing_upload_timestamp(self, client):
        """Reject download sessions without a signed upload timestamp."""
        with client.session_transaction() as sess:
            sess['file'] = 'test'
            sess['upload_id'] = 'a' * 32
            sess['type'] = 'file'

        response = client.get('/downloadpdf')

        assert response.status_code == 400

    def test_download_rejects_expired_upload_timestamp(self, client):
        """Reject download sessions that exceed the upload lifetime."""
        with client.session_transaction() as sess:
            sess['file'] = 'test'
            sess['upload_id'] = 'a' * 32
            sess['upload_timestamp'] = (
                time.time() -
                app.config['PERMANENT_SESSION_LIFETIME'].total_seconds() - 1)
            sess['type'] = 'file'

        response = client.get('/downloadpdf')

        assert response.status_code == 400

    @patch('app.linkrot.linkrot')
    @patch('app.shutil.make_archive')
    @patch('app.os.mkdir')
    @patch('app.os.remove')
    @patch('app.shutil.rmtree')
    @patch('app.send_from_directory')
    def test_download_rejects_traversal_filename(
            self, mock_send, mock_rmtree, mock_remove, mock_mkdir,
            mock_archive, mock_linkrot, client):
        """Reject forged session filenames before filesystem operations."""
        with client.session_transaction() as sess:
            sess['file'] = 'outside'
            sess['upload_id'] = '../outside'
            sess['path'] = '/etc/passwd'
            sess['type'] = 'file'

        response = client.get('/downloadpdf')

        assert response.status_code == 400
        mock_mkdir.assert_not_called()
        mock_archive.assert_not_called()
        mock_remove.assert_not_called()
        mock_rmtree.assert_not_called()
        mock_linkrot.assert_not_called()
        mock_send.assert_not_called()
