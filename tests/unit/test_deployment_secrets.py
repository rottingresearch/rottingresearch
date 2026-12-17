from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]


def test_docker_compose_requires_a_secret_key():
    compose = (ROOT / 'docker-compose.yml').read_text()

    assert '${APP_SECRET_KEY:?' in compose
    assert 'APP_SECRET_KEY=change_me' not in compose


def test_kubernetes_loads_secret_key_from_a_secret():
    deployment = (ROOT / 'kubernetes/rr-deployment.yaml').read_text()

    assert 'secretKeyRef:' in deployment
    assert 'name: rottingresearch-secrets' in deployment
    assert 'key: app-secret-key' in deployment
    assert 'value: change_me' not in deployment


def test_setup_generates_a_random_secret_key():
    setup = (ROOT / 'setup.sh').read_text()

    assert 'secrets.token_hex(32)' in setup
    assert '%R4nD0M_K3y&' not in setup
