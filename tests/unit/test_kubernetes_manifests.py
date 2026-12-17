from pathlib import Path


KUBERNETES_DIR = Path(__file__).resolve().parents[2] / 'kubernetes'


def test_web_service_matches_deployment_port_and_selector():
    deployment = (KUBERNETES_DIR / 'rr-deployment.yaml').read_text(encoding='utf-8')
    service = (KUBERNETES_DIR / 'rr-service.yaml').read_text(encoding='utf-8')

    assert 'containerPort: 8000' in deployment
    assert 'targetPort: 8000' in service
    assert 'app: rottingresearch\n    tier: rr' in service
    assert 'matchLabels:\n      app: rottingresearch\n      tier: rr' in deployment
    assert 'labels:\n        app: rottingresearch\n        tier: rr' in deployment


def test_worker_service_selector_matches_worker_deployment():
    deployment = (KUBERNETES_DIR / 'worker-deployment.yaml').read_text(encoding='utf-8')
    service = (KUBERNETES_DIR / 'worker-service.yaml').read_text(encoding='utf-8')

    assert 'app: rottingresearch\n    tier: worker' in service
    assert 'matchLabels:\n      app: rottingresearch\n      tier: worker' in deployment
    assert 'labels:\n        app: rottingresearch\n        tier: worker' in deployment


def test_web_and_worker_pvc_sources_are_nested_in_pod_spec():
    web_deployment = (KUBERNETES_DIR / 'rr-deployment.yaml').read_text(encoding='utf-8')
    worker_deployment = (KUBERNETES_DIR / 'worker-deployment.yaml').read_text(encoding='utf-8')

    assert '\n      volumes:\n' in web_deployment
    assert 'persistentVolumeClaim:\n          claimName: app-pvc' in web_deployment
    assert 'persistentVolumeClaim:\n          claimName: cache-pvc' in web_deployment
    assert 'persistentVolumeClaim:\n            claimName: cache-pvc' in worker_deployment
