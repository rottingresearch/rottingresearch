from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]


def test_docker_images_run_as_non_root():
    for name in ('Dockerfile', 'Worker-Dockerfile'):
        dockerfile = (ROOT / name).read_text(encoding='utf-8')
        assert 'USER 10001:10001' in dockerfile
        assert 'mkdir -p /tmp_dir' in dockerfile


def test_kubernetes_deployments_set_security_and_resources():
    for name in ('rr-deployment.yaml', 'worker-deployment.yaml'):
        deployment = (ROOT / 'kubernetes' / name).read_text(
            encoding='utf-8')
        assert 'runAsNonRoot: true' in deployment
        assert 'runAsUser: 10001' in deployment
        assert 'allowPrivilegeEscalation: false' in deployment
        assert 'readOnlyRootFilesystem: true' in deployment
        assert 'requests:' in deployment
        assert 'limits:' in deployment
        assert 'fsGroup: 10001' in deployment


def test_kubernetes_network_policies_limit_app_and_worker_traffic():
    policies = (ROOT / 'kubernetes' / 'network-policy.yaml').read_text(
        encoding='utf-8')
    assert policies.count('kind: NetworkPolicy') == 2
    assert 'tier: rr' in policies
    assert 'tier: worker' in policies
    assert 'ingress: []' in policies
    for port in ('53', '6379', '80', '443', '8000'):
        assert f'port: {port}' in policies
