from unittest.mock import patch, Mock
from io import BytesIO
import os
import pytest


class TestFileUploadWorkflow:
    """Test the complete file upload workflow."""
    
    @patch('app.validateCaptcha')
    @patch('app.pdfdata_task.delay')
    def test_complete_pdf_upload_workflow(self, mock_task, mock_captcha,
                                          client, sample_pdf_file):
        """Test complete PDF upload and processing workflow."""
        mock_captcha.return_value = True
        mock_task.return_value = Mock(id='task_123')
        
        # Upload PDF file
        with open(sample_pdf_file, 'rb') as f:
            response = client.post('/', data={
                'file': (f, 'test.pdf'),
                'g-recaptcha-response': 'valid_captcha'
            })
        
        assert response.status_code == 200
        mock_captcha.assert_called_once_with('valid_captcha')
        mock_task.assert_called_once()
    
    def test_invalid_file_upload_workflow(self, client):
        """Test workflow with invalid file type."""
        data = {
            'file': (BytesIO(b'not a pdf'), 'test.txt'),
            'g-recaptcha-response': 'valid_captcha'
        }
        
        response = client.post('/', data=data)
        assert response.status_code == 200
        # Should show error message for invalid file type
    
    def test_missing_file_workflow(self, client):
        """Test workflow with missing file."""
        response = client.post('/', data={
            'g-recaptcha-response': 'valid_captcha'
        })
        assert response.status_code == 200
        # Should return to upload form


class TestURLChecking:
    """Test that standalone URL checks cannot trigger outbound requests."""

    @pytest.mark.parametrize('url', [
        'http://127.0.0.1/',
        'http://169.254.169.254/latest/meta-data/',
        'http://[::1]/',
        'https://example.com/',
        '',
    ])
    @patch('socket.getaddrinfo')
    @patch('socket.socket.connect')
    def test_url_check_is_unavailable(self, mock_connect, mock_resolve, client, url):
        response = client.get('/check', query_string={'url': url})
        assert response.status_code == 404
        mock_resolve.assert_not_called()
        mock_connect.assert_not_called()

    def test_url_check_without_parameter_is_unavailable(self, client):
        assert client.get('/check').status_code == 404


class TestTaskResultWorkflow:
    """Test task result checking workflow."""
    
    @patch('app.AsyncResult')
    def test_task_result_complete_workflow(self, mock_result, client):
        """Test complete task result workflow."""
        mock_result_instance = Mock()
        mock_result_instance.ready.return_value = True
        mock_result_instance.successful.return_value = True
        mock_result_instance.result = {
            'metadata': {'Title': 'Test PDF'},
            'result_data': []
        }
        mock_result.return_value = mock_result_instance
        
        response = client.get('/result/task_123')
        
        assert response.status_code == 200
        result_data = response.get_json()
        assert result_data['ready'] is True
        assert result_data['successful'] is True
        assert 'metadata' in result_data['value']
    
    @patch('app.AsyncResult')
    def test_task_result_pending_workflow(self, mock_result, client):
        """Test pending task result workflow."""
        mock_result_instance = Mock()
        mock_result_instance.ready.return_value = False
        mock_result_instance.successful.return_value = False
        mock_result_instance.result = None
        mock_result.return_value = mock_result_instance
        
        response = client.get('/result/task_123')
        
        assert response.status_code == 200
        result_data = response.get_json()
        assert result_data['ready'] is False
        assert result_data['value'] is None


class TestDownloadWorkflow:
    """Test file download workflow."""
    
    @patch('app.linkrot.linkrot')
    @patch('app.shutil.make_archive')
    @patch('app.os.mkdir')
    @patch('app.os.remove')
    @patch('app.shutil.rmtree')
    @patch('app.send_from_directory')
    def test_download_workflow(self, mock_send, mock_rmtree, mock_remove,
                               mock_mkdir, mock_archive, mock_linkrot,
                               client):
        """Test complete download workflow."""
        mock_linkrot_instance = Mock()
        mock_linkrot.return_value = mock_linkrot_instance
        mock_send.return_value = 'file_download'
        
        # Set up session data
        with client.session_transaction() as sess:
            sess['file'] = 'test_document'
            sess['upload_id'] = 'a' * 32
            sess['path'] = '/etc/passwd'
            sess['type'] = 'file'
        with open(os.path.join(
                client.application.config['UPLOAD_FOLDER'], 'a' * 32 + '.pdf'), 'wb') as pdf:
            pdf.write(b'%PDF')
        
        client.get('/downloadpdf')
        
        # Verify all the expected calls were made
        mock_linkrot.assert_called_once_with(os.path.join(
            client.application.config['UPLOAD_FOLDER'], 'a' * 32 + '.pdf'))
        mock_linkrot_instance.download_pdfs.assert_called_once()
        mock_mkdir.assert_called_once()
        mock_archive.assert_called_once()
        mock_send.assert_called_once()
        assert mock_remove.call_count == 2
        mock_rmtree.assert_called_once()


class TestNavigationWorkflow:
    """Test navigation between pages."""
    
    def test_navigation_workflow(self, client):
        """Test navigation between different pages."""
        pages = [
            '/',
            '/about',
            '/projects',
            '/best-practices',
            '/research',
            '/policies',
            '/contribute'
        ]
        
        for page in pages:
            response = client.get(page)
            assert response.status_code == 200


class TestErrorHandling:
    """Test error handling workflows."""
    
    def test_404_error_workflow(self, client):
        """Test 404 error handling."""
        response = client.get('/nonexistent-page')
        assert response.status_code == 404
    
    @patch('app.validateCaptcha')
    def test_captcha_validation_error_workflow(self, mock_captcha, client):
        """Test captcha validation error workflow."""
        mock_captcha.return_value = False
        
        data = {
            'file': (BytesIO(b'%PDF-1.4\ntest'), 'test.pdf'),
            'g-recaptcha-response': 'invalid_captcha'
        }
        
        response = client.post('/', data=data)
        assert response.status_code == 200
        # Should return to upload form with captcha error
        mock_captcha.assert_called_once_with('invalid_captcha')


class TestSessionManagement:
    """Test session management across workflows."""
    
    @patch('app.validateCaptcha')
    @patch('app.pdfdata_task.delay')
    def test_session_data_persistence(self, mock_task, mock_captcha,
                                      client, sample_pdf_file):
        """Test that session data persists across requests."""
        mock_captcha.return_value = True
        mock_task.return_value = Mock(id='task_123')
        
        # Upload file and check session
        with open(sample_pdf_file, 'rb') as f:
            client.post('/', data={
                'file': (f, 'test.pdf'),
                'g-recaptcha-response': 'valid_captcha'
            })
        
        # Check that session contains expected data
        with client.session_transaction() as sess:
            assert 'file' in sess
            assert 'type' in sess
            assert 'upload_id' in sess
            assert sess['file'] == 'test'
            assert sess['type'] == 'file'
            upload_id = sess['upload_id']
        assert len(upload_id) == 32
        assert os.path.isfile(os.path.join(
            client.application.config['UPLOAD_FOLDER'], upload_id + '.pdf'))
