import re
from pathlib import Path


WORKFLOW_DIR = Path(__file__).resolve().parents[2] / '.github' / 'workflows'
ACTION_USE = re.compile(r'^\s*uses:\s*([^\s#]+)')
COMMIT_SHA = re.compile(r'^[^@]+@[0-9a-f]{40}$')


def test_workflow_actions_use_immutable_commit_shas():
    unpinned_actions = []

    for workflow in WORKFLOW_DIR.glob('*.yml'):
        for line_number, line in enumerate(
                workflow.read_text(encoding='utf-8').splitlines(), start=1):
            match = ACTION_USE.match(line)
            if match and not COMMIT_SHA.fullmatch(match.group(1)):
                unpinned_actions.append(
                    f'{workflow.name}:{line_number}: {match.group(1)}')

    assert not unpinned_actions, (
        'Workflow actions must be pinned to full commit SHAs:\n'
        + '\n'.join(unpinned_actions))
