from pathlib import Path


WORKFLOW_DIR = Path(__file__).resolve().parents[2] / '.github' / 'workflows'


def test_flake8_workflows_enforce_repository_wide_checks():
    for name in ('flake8.yml', 'test.yml'):
        workflow = (WORKFLOW_DIR / name).read_text(encoding='utf-8')
        assert 'flake8 . --count --show-source --statistics' in workflow
        assert '--exit-zero' not in workflow
        assert 'continue-on-error' not in workflow


def test_pylint_workflow_enforces_errors():
    workflow = (WORKFLOW_DIR / 'pylint.yml').read_text(encoding='utf-8')
    assert "git ls-files -z '*.py' | xargs -0 pylint --errors-only" in workflow
    assert 'continue-on-error' not in workflow
    assert 'pull_request' in workflow
