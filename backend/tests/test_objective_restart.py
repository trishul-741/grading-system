import pytest
from sqlalchemy.orm import Session

from app.grading.enums import RunStatus, TestOutcome as Outcome
from app.grading.local_worker_lock import objective_worker_lock, WorkerAlreadyRunning
from app.grading.worker import ObjectiveGradingWorker
from app.models import Submission
from app.models.objective_grading import ObjectiveGradingRun
from app.services.objective_grading_service import enqueue_objective_grading


def test_local_lock_prevents_duplicate_workers_and_releases_after_exit(tmp_path):
    path = tmp_path / 'worker.lock'
    with objective_worker_lock(path):
        with pytest.raises(WorkerAlreadyRunning):
            with objective_worker_lock(path):
                pytest.fail('A second worker acquired the lock')
    with objective_worker_lock(path):
        pass


def test_restart_preserves_committed_tests_and_makes_interrupted_submission_retryable(
    db_session, objective_records, users, tmp_path,
):
    objective_records.add_test('1', '1')
    objective_records.add_test('2', '2')
    run = enqueue_objective_grading(db_session, objective_records.assignment.id,
        objective_records.submission.id, actor=users['instructor'])
    run_id, assignment_id, submission_id = run.id, run.assignment_id, run.submission_id
    worker = ObjectiveGradingWorker(db_session, executor=object())
    assert worker._claim(run_id) == run_id
    run.results[0].outcome = Outcome.PASSED
    run.passed_tests = 1
    db_session.commit()
    db_session.rollback()

    with objective_worker_lock(tmp_path / 'worker.lock'), Session(db_session.get_bind()) as restarted:
        recovered = ObjectiveGradingWorker(restarted, executor=object())
        assert recovered.recover_interrupted_local_runs() == 1
        stored = restarted.get(ObjectiveGradingRun, run_id)
        assert stored.status == RunStatus.INCOMPLETE
        assert stored.error_category == 'WORKER_RESTARTED'
        assert stored.correctness_percentage is None
        assert [row.outcome for row in stored.results] == [Outcome.PASSED, Outcome.SKIPPED]
        assert restarted.get(Submission, submission_id).status == 'FAILED'
        assert recovered.recover_interrupted_local_runs() == 0

    db_session.expire_all()
    retried = enqueue_objective_grading(db_session, assignment_id, submission_id, actor=users['instructor'])
    assert retried.id != run_id and retried.status == RunStatus.QUEUED
    assert all(row.outcome == Outcome.PENDING for row in retried.results)
    with objective_worker_lock(tmp_path / 'worker.lock'):
        assert ObjectiveGradingWorker(db_session, executor=object()).recover_interrupted_local_runs() == 0
    assert retried.status == RunStatus.QUEUED
