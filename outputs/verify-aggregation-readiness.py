"""Read approval readiness through the live instructor API and prepare a review draft."""

import json
from pathlib import Path
import re
import sys
from urllib.request import Request, urlopen
from uuid import UUID

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.auth.config import AuthSettings
from app.auth.service import issue_session
from app.database import SessionLocal
from app.models import Assignment, User


assignment_id = '58ada40d-f311-4be8-be4a-2c01297137b2'
submission_id = 'aa8b9a34-1510-464e-81b2-06cb9749dd9e'
with SessionLocal() as db:
    assignment = db.get(Assignment, UUID(assignment_id))
    actor = db.get(User, assignment.created_by)
    token = issue_session(db, actor, AuthSettings()).access_token


def api(path, method='GET'):
    request = Request('http://127.0.0.1:5173/api' + path, method=method,
                      headers={'Authorization': 'Bearer ' + token})
    with urlopen(request, timeout=20) as response:
        return json.loads(response.read()) if response.status != 204 else None


try:
    base = f'/assignments/{assignment_id}'
    workflow = api(f'{base}/submissions/{submission_id}/grading-workflow')
    assert workflow['configuration_version'] == 11
    assert workflow['aggregation_approval'] is None
    assert all(engine['latest_run']['configuration_version'] == 11 for engine in workflow['engines'])
    rubrics = api(base + '/rubrics/')
    tests = api(base + '/tests/')
    mappings = []
    for rubric in rubrics:
        scope = re.sub(r'[^a-z0-9]+', '-', rubric['criterion'].strip().lower()).strip('-')
        mappings.append({
            'criterion_id': rubric['id'], 'criterion': rubric['criterion'],
            'source': 'OBJECTIVE' if rubric['evaluation_type'] == 'TEST' else 'LLM',
            'objective_test_ids': [test['id'] for test in tests if test['status'] == 'APPROVED'] if rubric['evaluation_type'] == 'TEST' else [],
            'semantic_scope_ids': [scope + '-' + rubric['id'][:8]],
            'semantic_scope_statement': (rubric['description'] or rubric['criterion']).strip()[:1000],
        })
    report = {'assignment_id': assignment_id, 'submission_id': submission_id,
              'configuration_version': workflow['configuration_version'], 'approval_status': 'REVIEW_REQUIRED',
              'draft_mappings': mappings, 'instructor_confirmation_required': True,
              'workflow': workflow}
    Path(__file__).with_name('aggregation-review-draft.json').write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({'configuration_version': workflow['configuration_version'], 'approval_status': report['approval_status'],
                      'draft_criteria': len(mappings), 'live_api': 'PASSED'}))
finally:
    api('/auth/logout', 'POST')
