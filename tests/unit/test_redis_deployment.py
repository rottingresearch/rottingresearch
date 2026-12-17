import json
import os
from pathlib import Path
import shutil
import subprocess

import pytest


ROOT = Path(__file__).resolve().parents[2]
PASSWORD = 'a' * 64


def compose_config(password):
    if not shutil.which('docker'):
        pytest.skip('Docker Compose is not installed')
    version = subprocess.run(
        ['docker', 'compose', 'version'], capture_output=True, check=False,
    )
    if version.returncode:
        pytest.skip('Docker Compose is not installed')
    env = os.environ.copy()
    env.pop('REDIS_PASSWORD', None)
    if password is not None:
        env['REDIS_PASSWORD'] = password
    return subprocess.run(
        ['docker', 'compose', 'config', '--format', 'json'],
        cwd=ROOT, env=env, capture_output=True, text=True, check=False,
    )


def test_compose_requires_password():
    result = compose_config(None)
    assert result.returncode != 0
    assert 'REDIS_PASSWORD' in result.stderr


def test_compose_authenticates_and_isolates_broker():
    result = compose_config(PASSWORD)
    assert result.returncode == 0, result.stderr
    config = json.loads(result.stdout)
    services = config['services']
    url = f'redis://:{PASSWORD}@redis:6379/0'
    assert services['rr']['environment']['REDIS_URL'] == url
    assert services['worker']['environment']['REDIS_URL'] == url
    assert services['redis']['environment']['REDIS_PASSWORD'] == PASSWORD
    assert set(services['redis']['networks']) == {'broker'}
    assert set(services['rr']['networks']) == {'broker', 'default'}
    assert set(services['worker']['networks']) == {'broker', 'default'}
    assert config['networks']['broker']['internal'] is True
    assert not services['redis'].get('ports')


@pytest.mark.parametrize('password,valid', [
    ('short', False),
    ('a' * 63, False),
    ('a' * 63 + '@', False),
    (PASSWORD, True),
])
def test_valkey_entrypoint_rejects_invalid_password(password, valid):
    config = json.loads(compose_config(PASSWORD).stdout)
    script = config['services']['redis']['entrypoint'][2].replace('$$', '$')
    start_server = (
        'exec tini -- docker-entrypoint.sh valkey-server --requirepass '
        '"$REDIS_PASSWORD"'
    )
    assert start_server in script
    script = script.replace(start_server, 'exit 0')
    result = subprocess.run(
        ['/bin/sh', '-c', script], env={'REDIS_PASSWORD': password},
        capture_output=True, text=True, check=False,
    )
    assert (result.returncode == 0) is valid


def test_kubernetes_uses_shared_redis_secret():
    for name in ('rr-deployment.yaml', 'worker-deployment.yaml'):
        manifest = (ROOT / 'kubernetes' / name).read_text(encoding='utf-8')
        assert ('- name: REDIS_URL\n'
                '          valueFrom:\n'
                '            secretKeyRef:\n'
                '              name: redis-credentials\n'
                '              key: url') in manifest
