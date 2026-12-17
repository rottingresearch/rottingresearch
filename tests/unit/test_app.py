from unittest.mock import patch, Mock
from io import BytesIO
import os
import time
import zipfile
import pytest
from flask import session
import requests
from app import app, allowed_file, validateCaptcha, pdfdata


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

    def test_upload_form_get(self, client):
        """Test GET request to upload form."""
        response = client.get('/')
        assert response.status_code == 200
        assert b'upload.html' in response.data or b'captcha' in response.data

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

    @patch('app.requests.post')
    def test_upload_missing_captcha(self, mock_post, client, sample_pdf_file):
        """Test upload without a captcha response."""
        with open(sample_pdf_file, 'rb') as f:
            response = client.post('/', data={'file': (f, 'test.pdf')})

        assert response.status_code == 200
        assert b'reCAPTCHA verification failed!' in response.data
        mock_post.assert_not_called()


class TestValidateCaptcha:
    """Test captcha validation."""

    @patch('requests.post')
    def test_validate_captcha_dev_env(self, mock_post, monkeypatch):
        """Test captcha validation in dev environment."""
        monkeypatch.setitem(app.config, 'ENV', 'DEV')
        result = validateCaptcha('any_response')
        assert result is True
        mock_post.assert_not_called()

    @patch('requests.post')
    def test_validate_captcha_prod_env_success(self, mock_post):
        """Test successful captcha validation in prod environment."""
        app.config['ENV'] = 'PROD'
        app.config['CAPTCHA_SECRET_KEY'] = 'test_secret'
        mock_post.return_value.json.return_value = {'success': True}

        result = validateCaptcha('valid_response&secret=other+value')
        assert result is True
        mock_post.assert_called_once_with(
            'https://www.google.com/recaptcha/api/siteverify',
            data={'secret': 'test_secret',
                  'response': 'valid_response&secret=other+value'},
            timeout=5,
        )

    @patch('requests.post')
    def test_validate_captcha_prod_env_failure(self, mock_post):
        """Test failed captcha validation in prod environment."""
        app.config['ENV'] = 'PROD'
        app.config['CAPTCHA_SECRET_KEY'] = 'test_secret'
        mock_post.return_value.json.return_value = {'success': False}

        result = validateCaptcha('invalid_response')
        assert result is False

    @patch('requests.post')
    def test_validate_captcha_request_failure(self, mock_post, monkeypatch):
        """Test that network errors fail captcha validation."""
        monkeypatch.setitem(app.config, 'ENV', 'PROD')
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
    def test_download_pdf(self, mock_linkrot, client):
        """Test PDF download functionality."""
        def download(folder):
            with open(os.path.join(folder, 'reference.pdf'), 'wb') as pdf:
                pdf.write(b'reference')

        mock_linkrot.return_value.download_pdfs.side_effect = download

        with client.session_transaction() as sess:
            sess['file'] = 'test'
            sess['upload_id'] = 'a' * 32
            sess['upload_timestamp'] = time.time()
            sess['path'] = '/etc/passwd'
            sess['type'] = 'file'
        pdf_path = os.path.join(app.config['UPLOAD_FOLDER'], 'a' * 32 + '.pdf')
        with open(pdf_path, 'wb') as pdf:
            pdf.write(b'%PDF')

        response = client.get('/downloadpdf')

        assert response.status_code == 200
        assert os.path.exists(pdf_path)
        with zipfile.ZipFile(BytesIO(response.data)) as archive:
            assert archive.read('reference.pdf') == b'reference'
        assert response.content_length == len(response.data)
        response.close()
        assert not os.path.exists(pdf_path)
        mock_linkrot.assert_called_once_with(pdf_path)

    @pytest.mark.parametrize('failure', ['download', 'archive', 'send'])
    def test_download_failure_cleans_workspace_and_allows_retry(
            self, client, tmp_path, monkeypatch, failure):
        """Failures leave the upload intact and do not block retries."""
        monkeypatch.setattr('tempfile.tempdir', str(tmp_path))
        with client.session_transaction() as sess:
            sess.update(file='test', upload_id='a' * 32,
                        upload_timestamp=time.time(), type='file')
        pdf_path = os.path.join(app.config['UPLOAD_FOLDER'], 'a' * 32 + '.pdf')
        with open(pdf_path, 'wb') as pdf:
            pdf.write(b'%PDF')

        with patch('app.linkrot.linkrot') as mock_linkrot:
            target = {
                'download': 'app.linkrot.linkrot',
                'archive': 'app.shutil.make_archive',
                'send': 'app.send_file',
            }[failure]
            if failure == 'download':
                mock_linkrot.return_value.download_pdfs.side_effect = OSError('failed')
                with pytest.raises(OSError):
                    client.get('/downloadpdf')
                mock_linkrot.return_value.download_pdfs.side_effect = None
            else:
                with patch(target, side_effect=OSError('failed')):
                    with pytest.raises(OSError):
                        client.get('/downloadpdf')
            assert os.path.exists(pdf_path)
            assert list(tmp_path.iterdir()) == []
            response = client.get('/downloadpdf')
            assert response.status_code == 200
            response.get_data()
            response.close()
            assert not os.path.exists(pdf_path)
            assert list(tmp_path.iterdir()) == []

    @patch('app.linkrot.linkrot')
    def test_interrupted_download_can_be_retried(self, mock_linkrot, client):
        """Closing a partially consumed response preserves the upload."""
        with client.session_transaction() as sess:
            sess.update(file='test', upload_id='a' * 32,
                        upload_timestamp=time.time(), type='file')
        pdf_path = os.path.join(app.config['UPLOAD_FOLDER'], 'a' * 32 + '.pdf')
        with open(pdf_path, 'wb') as pdf:
            pdf.write(b'%PDF')
        response = client.get('/downloadpdf')
        response.close()
        assert os.path.exists(pdf_path)
        retry = client.get('/downloadpdf')
        assert retry.status_code == 200
        retry.get_data()
        retry.close()
        assert not os.path.exists(pdf_path)
        assert mock_linkrot.call_count == 2

    @patch('app.linkrot.linkrot')
    def test_concurrent_downloads_ignore_stale_workspace(self, mock_linkrot, client):
        """Independent responses do not collide with each other or old files."""
        with client.session_transaction() as sess:
            sess.update(file='test', upload_id='a' * 32,
                        upload_timestamp=time.time(), type='file')
        folder = app.config['UPLOAD_FOLDER']
        pdf_path = os.path.join(folder, 'a' * 32 + '.pdf')
        with open(pdf_path, 'wb') as pdf:
            pdf.write(b'%PDF')
        os.mkdir(os.path.join(folder, 'a' * 32))
        with open(os.path.join(folder, 'a' * 32 + '.zip'), 'wb') as stale:
            stale.write(b'stale')

        first = client.get('/downloadpdf')
        second = client.get('/downloadpdf')
        assert first.status_code == second.status_code == 200
        assert zipfile.is_zipfile(BytesIO(first.get_data()))
        assert zipfile.is_zipfile(BytesIO(second.get_data()))
        first.close()
        second.close()
        assert not os.path.exists(pdf_path)
        assert mock_linkrot.call_count == 2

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
    @patch('app.send_file')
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
