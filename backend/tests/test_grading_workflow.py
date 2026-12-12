from decimal import Decimal
from uuid import uuid4
import pytest
from sqlalchemy import select
from app.enums import EvaluationType
from app.models import Rubric, LLMGradingRun
from app.grading.config import ObjectiveGradingSettings
from app.llm_grading.config import LLMGradingSettings


@pytest.fixture
def workflow_api(client, objective_records, db_session):
    # These getters are called by the coordinator, not FastAPI dependencies.
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr('app.routers.grading_workflow.get_objective_grading_settings', lambda: ObjectiveGradingSettings(api_enabled=True))
        patch.setattr('app.routers.grading_workflow.get_llm_grading_settings', lambda: LLMGradingSettings(provider='openai_compatible', model='test-model', api_key='test-key'))
        db_session.add(Rubric(assignment_id=objective_records.assignment.id, criterion='Readability', max_marks=Decimal('5'), weight=Decimal('100'), evaluation_type=EvaluationType.LLM))
        db_session.commit()
        path=f'/assignments/{objective_records.assignment.id}/submissions/{objective_records.submission.id}/grading-workflow'
        yield client, path


def test_status_is_read_only_and_does_not_claim_liveness(workflow_api, db_session):
    client,path=workflow_api
    result=client.get(path)
    assert result.status_code==200 and result.headers['cache-control']=='no-store'
    objective,llm=result.json()['engines']
    assert not objective['required'] and not objective['can_queue']
    assert llm['required'] and llm['can_queue'] and llm['worker_status']=='UNKNOWN'
    assert not list(db_session.scalars(select(LLMGradingRun)))
    assert 'test-key' not in result.text
    assert result.json()['aggregation_approval'] is None
    assert isinstance(result.json()['configuration_version'], int)


def test_workflow_reports_current_approval_and_run_configuration(workflow_api, objective_records, db_session):
    client, path = workflow_api
    rubric = db_session.scalar(select(Rubric).where(Rubric.assignment_id == objective_records.assignment.id))
    queued = client.post(path + '/dispatch', json={'engine': 'LLM'}).json()
    before = client.get(path).json()
    approval = client.post(f'/assignments/{objective_records.assignment.id}/grade-aggregation-approvals/', json={
        'semantic_non_overlap_confirmed': True,
        'mappings': [{'criterion_id': str(rubric.id), 'source': 'LLM', 'objective_test_ids': [],
                      'semantic_scope_ids': ['readability'], 'semantic_scope_statement': 'Naming and structure'}],
    })
    assert approval.status_code == 201
    after = client.get(path).json()
    assert after['aggregation_approval']['id'] == approval.json()['id']
    assert after['aggregation_approval']['configuration_version'] == after['configuration_version']
    assert after['engines'][1]['latest_run']['id'] == queued['run_id']
    assert after['engines'][1]['latest_run']['configuration_version'] == before['configuration_version']
    assert after['engines'][1]['latest_run']['configuration_version'] < after['configuration_version']
    objective_records.assignment.grading_config_version += 1
    db_session.commit()
    assert client.get(path).json()['aggregation_approval'] is None


def test_dispatch_uses_durable_queue_and_blocks_duplicates(workflow_api):
    client,path=workflow_api
    result=client.post(path+'/dispatch',json={'engine':'LLM'})
    assert result.status_code==202 and result.json()['status']=='QUEUED'
    state=client.get(path).json()['engines'][1]
    assert state['latest_run']['id']==result.json()['run_id'] and not state['can_queue']
    assert client.post(path+'/dispatch',json={'engine':'LLM'}).status_code==409


def test_no_implicit_objective_or_combined_dispatch(workflow_api):
    client,path=workflow_api
    assert client.post(path+'/dispatch',json={'engine':'OBJECTIVE'}).status_code==409
    assert client.post(path+'/dispatch',json={'engine':'BOTH'}).status_code==422
    assert client.post(path+'/dispatch',json={'engine':'LLM','model':'override'}).status_code==422


@pytest.mark.parametrize('role',['student','other_student','other_instructor','other_ta','inactive'])
def test_workflow_preserves_assignment_authorization(workflow_api, token_for, role):
    client,path=workflow_api
    headers={'Authorization':'Bearer '+token_for(role)}
    assert client.get(path,headers=headers).status_code in {401,403,404}
    assert client.post(path+'/dispatch',headers=headers,json={'engine':'LLM'}).status_code in {401,403,404}


def test_wrong_assignment_submission_pair_is_rejected(workflow_api):
    client,path=workflow_api
    parts=path.split('/');parts[4]=str(uuid4())
    assert client.get('/'.join(parts)).status_code==404


def test_hybrid_mapping_is_blocked(workflow_api, objective_records, db_session):
    client,path=workflow_api
    r=db_session.scalar(select(Rubric));r.evaluation_type=EvaluationType.HYBRID;db_session.commit()
    assert not any(e['can_queue'] for e in client.get(path).json()['engines'])
    assert client.post(path+'/dispatch',json={'engine':'LLM'}).status_code==409


def test_objective_dispatch_respects_gate_and_approved_tests(workflow_api, objective_records, db_session, monkeypatch):
    client,path=workflow_api
    r=db_session.scalar(select(Rubric));r.evaluation_type=EvaluationType.TEST;db_session.commit()
    assert client.post(path+'/dispatch',json={'engine':'OBJECTIVE'}).status_code==409
    objective_records.add_test('1','1')
    monkeypatch.setattr('app.routers.grading_workflow.get_objective_grading_settings', lambda: ObjectiveGradingSettings(api_enabled=False))
    assert client.post(path+'/dispatch',json={'engine':'OBJECTIVE'}).status_code==409
    monkeypatch.setattr('app.routers.grading_workflow.get_objective_grading_settings', lambda: ObjectiveGradingSettings(api_enabled=True))
    result=client.post(path+'/dispatch',json={'engine':'OBJECTIVE'})
    assert result.status_code==202 and result.json()['status']=='QUEUED'


def test_bad_llm_configuration_is_reported_without_secrets(workflow_api, monkeypatch):
    client,path=workflow_api
    monkeypatch.setattr('app.routers.grading_workflow.get_llm_grading_settings', lambda: LLMGradingSettings(provider='unsupported', model='model', api_key='private-key'))
    result=client.get(path)
    assert result.status_code==200
    assert not result.json()['engines'][1]['configured']
    assert 'private-key' not in result.text
    assert client.post(path+'/dispatch',json={'engine':'LLM'}).status_code==409
