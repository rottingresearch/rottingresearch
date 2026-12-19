import re
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
IMAGE_REFERENCE = re.compile(r'^[\w./:-]+@sha256:[0-9a-f]{64}$')
FROM_IMAGE = re.compile(r'^\s*FROM\s+(\S+)')
IMAGE_FIELD = re.compile(r'^\s*image:\s*["\']?([^"\'\s]+)')


def test_container_images_are_pinned_to_digests():
    files = (
        ROOT / 'Dockerfile',
        ROOT / 'Worker-Dockerfile',
        ROOT / 'docker-compose.yml',
        ROOT / '.github' / 'workflows' / 'test.yml',
        ROOT / 'kubernetes' / 'rr-deployment.yaml',
        ROOT / 'kubernetes' / 'worker-deployment.yaml',
    )
    unpinned_images = []

    for path in files:
        reference_pattern = FROM_IMAGE if path.name.endswith('Dockerfile') else IMAGE_FIELD
        for line_number, line in enumerate(
                path.read_text(encoding='utf-8').splitlines(), start=1):
            match = reference_pattern.match(line)
            if match and not IMAGE_REFERENCE.fullmatch(match.group(1)):
                unpinned_images.append(
                    f'{path.relative_to(ROOT)}:{line_number}: {match.group(1)}')

    assert not unpinned_images, (
        'Container images must be pinned to immutable digests:\n'
        + '\n'.join(unpinned_images))
