import os
import re
from io import BytesIO
from unittest.mock import patch

import pytest

from app import app


@pytest.fixture
def csrf_client(client, monkeypatch):
    monkeypatch.setitem(app.config, 'WTF_CSRF_ENABLED', True)
    return client


def csrf_token(client):
    response = client.get('/')
    assert response.status_code == 200
    match = re.search(rb'name="csrf_token" value="([^"]+)"', response.data)
    assert match
    return match.group(1).decode()


@pytest.mark.parametrize('path', ['/', '/downloadpdf'])
@pytest.mark.parametrize('token', [None, 'invalid'])
def test_post_rejects_missing_or_invalid_csrf(csrf_client, path, token):
    data = {'file': (BytesIO(b'%PDF-1.4'), 'test.pdf')}
    if token is not None:
        data['csrf_token'] = token
    with patch('app.validateCaptcha') as captcha, patch('app.pdfdata') as pdfdata:
        response = csrf_client.post(path, data=data)
    assert response.status_code == 400
    captcha.assert_not_called()
    pdfdata.assert_not_called()
    assert not os.listdir(app.config['UPLOAD_FOLDER'])


def test_csrf_token_is_bound_to_session(csrf_client):
    token = csrf_token(csrf_client)
    with app.test_client() as other_client:
        response = other_client.post('/', data={'csrf_token': token})
    assert response.status_code == 400


def test_upload_accepts_valid_csrf_token(csrf_client):
    token = csrf_token(csrf_client)
    with patch('app.validateCaptcha', return_value=True), \
            patch('app.pdfdata', return_value=({}, [], [], [], [], 'task_id')) as pdfdata:
        response = csrf_client.post('/', data={
            'csrf_token': token,
            'file': (BytesIO(b'%PDF-1.4'), 'test.pdf'),
            'g-recaptcha-response': 'test',
        })
    assert response.status_code == 200
    pdfdata.assert_called_once()


def test_post_accepts_csrf_header(csrf_client):
    token = csrf_token(csrf_client)
    response = csrf_client.post('/', headers={'X-CSRFToken': token})
    assert response.status_code == 200
