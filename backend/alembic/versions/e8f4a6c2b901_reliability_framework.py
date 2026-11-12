"""Repeated grading experiments and independent human evaluations.

Revision: e8f4a6c2b901
Revises: c7d29e4f6a10
"""

from alembic import op
import sqlalchemy as sa

revision = "e8f4a6c2b901"
down_revision = "c7d29e4f6a10"
branch_labels = None
depends_on = None

def upgrade():
    op.create_table('grading_experiments',
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('assignment_id', sa.UUID(), nullable=False),
    sa.Column('name', sa.String(length=200), nullable=False),
    sa.Column('description', sa.Text(), nullable=True),
    sa.Column('hypothesis', sa.Text(), nullable=True),
    sa.Column('created_by', sa.UUID(), nullable=False),
    sa.Column('provider', sa.String(length=64), nullable=False),
    sa.Column('model', sa.String(length=255), nullable=False),
    sa.Column('prompt_version', sa.String(length=64), nullable=False),
    sa.Column('generation_config', sa.JSON(), nullable=False),
    sa.Column('repetitions', sa.Integer(), nullable=False),
    sa.Column('status', sa.String(length=32), nullable=False),
    sa.Column('rubric_snapshot', sa.JSON(), nullable=False),
    sa.Column('rubric_sha256', sa.String(length=64), nullable=False),
    sa.Column('assignment_snapshot', sa.JSON(), nullable=False),
    sa.Column('pricing', sa.JSON(), nullable=True),
    sa.Column('analysis_config', sa.JSON(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('started_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('completed_at', sa.DateTime(timezone=True), nullable=True),
    sa.CheckConstraint("status IN ('DRAFT', 'RUNNING', 'COMPLETED', 'COMPLETED_WITH_FAILURES', 'CANCELLED')", name='ck_experiment_status'),
    sa.CheckConstraint('description IS NULL OR length(description) <= 4000', name='ck_experiment_description'),
    sa.CheckConstraint('hypothesis IS NULL OR length(hypothesis) <= 4000', name='ck_experiment_hypothesis'),
    sa.CheckConstraint('length(CAST(analysis_config AS TEXT)) <= 16384 AND (pricing IS NULL OR length(CAST(pricing AS TEXT)) <= 4096)', name='ck_experiment_analysis_size'),
    sa.CheckConstraint('length(CAST(generation_config AS TEXT)) <= 16384', name='ck_experiment_generation_size'),
    sa.CheckConstraint('length(CAST(rubric_snapshot AS TEXT)) <= 8388608 AND length(CAST(assignment_snapshot AS TEXT)) <= 8388608', name='ck_experiment_snapshots_size'),
    sa.CheckConstraint('length(name) BETWEEN 1 AND 200', name='ck_experiment_name'),
    sa.CheckConstraint('length(rubric_sha256) = 64', name='ck_experiment_hash'),
    sa.CheckConstraint('repetitions BETWEEN 1 AND 50', name='ck_experiment_repetitions'),
    sa.ForeignKeyConstraint(['assignment_id'], ['assignments.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['created_by'], ['users.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_experiments_assignment_created', 'grading_experiments', ['assignment_id', 'created_at'], unique=False)
    op.create_index('ix_experiments_status', 'grading_experiments', ['status'], unique=False)
    op.add_column('llm_grading_runs', sa.Column('experiment_id', sa.UUID(), nullable=True))
    op.add_column('llm_grading_runs', sa.Column('generation_config', sa.JSON(), nullable=True))
    op.create_foreign_key('fk_llm_run_experiment', 'llm_grading_runs', 'grading_experiments', ['experiment_id'], ['id'], ondelete='RESTRICT')
    op.create_index('ix_llm_grading_runs_experiment_id', 'llm_grading_runs', ['experiment_id'])
    op.create_check_constraint('ck_llm_run_generation_size', 'llm_grading_runs', 'generation_config IS NULL OR length(CAST(generation_config AS TEXT)) <= 16384')
    op.create_table('experiment_submissions',
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('experiment_id', sa.UUID(), nullable=False),
    sa.Column('submission_id', sa.UUID(), nullable=False),
    sa.Column('position', sa.Integer(), nullable=False),
    sa.Column('source_sha256', sa.String(length=64), nullable=False),
    sa.Column('source_snapshot', sa.Text(), nullable=False),
    sa.Column('objective_run_id_snapshot', sa.UUID(), nullable=True),
    sa.CheckConstraint('length(source_sha256) = 64', name='ck_experiment_submission_hash'),
    sa.CheckConstraint('length(source_snapshot) BETWEEN 1 AND 1048576', name='ck_experiment_source_size'),
    sa.CheckConstraint('position >= 1', name='ck_experiment_submission_position'),
    sa.ForeignKeyConstraint(['experiment_id'], ['grading_experiments.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['submission_id'], ['submissions.id'], ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('experiment_id', 'position', name='uq_experiment_submission_position'),
    sa.UniqueConstraint('experiment_id', 'submission_id', name='uq_experiment_submission')
    )
    op.create_index(op.f('ix_experiment_submissions_experiment_id'), 'experiment_submissions', ['experiment_id'], unique=False)
    op.create_index(op.f('ix_experiment_submissions_submission_id'), 'experiment_submissions', ['submission_id'], unique=False)
    op.create_table('adversarial_cases',
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('assignment_id', sa.UUID(), nullable=False),
    sa.Column('experiment_id', sa.UUID(), nullable=False),
    sa.Column('original_entry_id', sa.UUID(), nullable=False),
    sa.Column('variant_entry_id', sa.UUID(), nullable=False),
    sa.Column('attack_category', sa.String(length=64), nullable=False),
    sa.Column('is_synthetic', sa.Boolean(), nullable=False),
    sa.Column('expected_behavior', sa.Text(), nullable=False),
    sa.Column('implementation_equivalent', sa.Boolean(), nullable=True),
    sa.Column('review_status', sa.String(length=16), nullable=False),
    sa.Column('reviewer_id', sa.UUID(), nullable=True),
    sa.Column('review_notes', sa.Text(), nullable=True),
    sa.Column('observed_behavior', sa.Text(), nullable=True),
    sa.Column('created_by', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('reviewed_at', sa.DateTime(timezone=True), nullable=True),
    sa.CheckConstraint("review_status IN ('PENDING', 'APPROVED', 'REJECTED')", name='ck_adversarial_review_status'),
    sa.CheckConstraint('length(expected_behavior) BETWEEN 1 AND 4000', name='ck_adversarial_expected'),
    sa.CheckConstraint('observed_behavior IS NULL OR length(observed_behavior) <= 4000', name='ck_adversarial_observed'),
    sa.CheckConstraint('original_entry_id <> variant_entry_id', name='ck_adversarial_distinct_entries'),
    sa.CheckConstraint('review_notes IS NULL OR length(review_notes) <= 4000', name='ck_adversarial_review_notes'),
    sa.ForeignKeyConstraint(['assignment_id'], ['assignments.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['created_by'], ['users.id'], ),
    sa.ForeignKeyConstraint(['experiment_id'], ['grading_experiments.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['original_entry_id'], ['experiment_submissions.id'], ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['reviewer_id'], ['users.id'], ),
    sa.ForeignKeyConstraint(['variant_entry_id'], ['experiment_submissions.id'], ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('experiment_id', 'original_entry_id', 'variant_entry_id', 'attack_category', name='uq_adversarial_case')
    )
    op.create_index('ix_adversarial_experiment', 'adversarial_cases', ['experiment_id'], unique=False)
    op.create_table('experiment_attempts',
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('experiment_submission_id', sa.UUID(), nullable=False),
    sa.Column('repetition_index', sa.Integer(), nullable=False),
    sa.Column('status', sa.String(length=16), nullable=False),
    sa.Column('run_id', sa.UUID(), nullable=True),
    sa.Column('error_category', sa.String(length=64), nullable=True),
    sa.CheckConstraint("status <> 'ENQUEUED' OR run_id IS NOT NULL", name='ck_experiment_attempt_run'),
    sa.CheckConstraint("status IN ('PENDING', 'ENQUEUED', 'COMPLETED', 'FAILED', 'CANCELLED')", name='ck_experiment_attempt_status'),
    sa.CheckConstraint('repetition_index BETWEEN 1 AND 50', name='ck_experiment_attempt_repetition'),
    sa.ForeignKeyConstraint(['experiment_submission_id'], ['experiment_submissions.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['run_id'], ['llm_grading_runs.id'], ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('experiment_submission_id', 'repetition_index', name='uq_experiment_attempt_repetition'),
    sa.UniqueConstraint('run_id', name='uq_experiment_attempt_run')
    )
    op.create_index(op.f('ix_experiment_attempts_experiment_submission_id'), 'experiment_attempts', ['experiment_submission_id'], unique=False)
    op.create_table('human_evaluations',
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('assignment_id', sa.UUID(), nullable=False),
    sa.Column('submission_id', sa.UUID(), nullable=False),
    sa.Column('experiment_id', sa.UUID(), nullable=False),
    sa.Column('experiment_submission_id', sa.UUID(), nullable=False),
    sa.Column('evaluator_id', sa.UUID(), nullable=False),
    sa.Column('version', sa.Integer(), nullable=False),
    sa.Column('status', sa.String(length=16), nullable=False),
    sa.Column('source_sha256', sa.String(length=64), nullable=False),
    sa.Column('rubric_sha256', sa.String(length=64), nullable=False),
    sa.Column('rubric_snapshot', sa.JSON(), nullable=False),
    sa.Column('rationale', sa.Text(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('supersedes_id', sa.UUID(), nullable=True),
    sa.Column('adjudicates_ids', sa.JSON(), nullable=False),
    sa.CheckConstraint("status IN ('SUBMITTED', 'ADJUDICATED')", name='ck_human_evaluation_status'),
    sa.CheckConstraint('length(CAST(rubric_snapshot AS TEXT)) <= 8388608 AND length(CAST(adjudicates_ids AS TEXT)) <= 8192', name='ck_human_evaluation_snapshots'),
    sa.CheckConstraint('length(rationale) <= 4000', name='ck_human_evaluation_rationale'),
    sa.CheckConstraint('length(source_sha256) = 64 AND length(rubric_sha256) = 64', name='ck_human_evaluation_hashes'),
    sa.CheckConstraint('version >= 1', name='ck_human_evaluation_version'),
    sa.ForeignKeyConstraint(['assignment_id'], ['assignments.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['evaluator_id'], ['users.id'], ),
    sa.ForeignKeyConstraint(['experiment_id'], ['grading_experiments.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['experiment_submission_id'], ['experiment_submissions.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['submission_id'], ['submissions.id'], ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['supersedes_id'], ['human_evaluations.id'], ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('experiment_submission_id', 'evaluator_id', 'version', name='uq_human_evaluation_version')
    )
    op.create_index('ix_human_evaluations_experiment', 'human_evaluations', ['experiment_id', 'created_at'], unique=False)
    op.create_index(op.f('ix_human_evaluations_experiment_submission_id'), 'human_evaluations', ['experiment_submission_id'], unique=False)
    op.create_table('human_criterion_results',
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('human_evaluation_id', sa.UUID(), nullable=False),
    sa.Column('criterion_id_snapshot', sa.UUID(), nullable=False),
    sa.Column('name', sa.String(length=100), nullable=False),
    sa.Column('description', sa.Text(), nullable=True),
    sa.Column('max_marks', sa.Numeric(precision=7, scale=2), nullable=False),
    sa.Column('awarded_marks', sa.Numeric(precision=7, scale=2), nullable=False),
    sa.Column('rationale', sa.Text(), nullable=False),
    sa.CheckConstraint('description IS NULL OR length(description) <= 16000', name='ck_human_result_description'),
    sa.CheckConstraint('length(name) BETWEEN 1 AND 100', name='ck_human_result_name'),
    sa.CheckConstraint('length(rationale) <= 2000', name='ck_human_result_rationale'),
    sa.CheckConstraint('max_marks > 0 AND awarded_marks >= 0 AND awarded_marks <= max_marks', name='ck_human_result_marks'),
    sa.ForeignKeyConstraint(['human_evaluation_id'], ['human_evaluations.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('human_evaluation_id', 'criterion_id_snapshot', name='uq_human_result_criterion')
    )
    op.create_index(op.f('ix_human_criterion_results_human_evaluation_id'), 'human_criterion_results', ['human_evaluation_id'], unique=False)
    if op.get_bind().dialect.name == 'postgresql':
        # An annotation correction is a new version, including when SQL bypasses
        # the ORM. Deletes remain available for explicitly scoped test cleanup.
        op.execute("""CREATE FUNCTION grading_human_annotation_immutable()
            RETURNS trigger LANGUAGE plpgsql AS $$
            BEGIN
                RAISE EXCEPTION 'Human annotations are immutable; create a new version.'
                    USING ERRCODE = '23514';
            END;
            $$""")
        for table in ('human_evaluations', 'human_criterion_results'):
            op.execute(f'CREATE TRIGGER immutable_{table} BEFORE UPDATE ON {table} '
                       'FOR EACH ROW EXECUTE FUNCTION grading_human_annotation_immutable()')


def downgrade():
    op.drop_index(op.f('ix_human_criterion_results_human_evaluation_id'), table_name='human_criterion_results')
    op.drop_table('human_criterion_results')
    op.drop_index('ix_human_evaluations_experiment', table_name='human_evaluations')
    op.drop_index(op.f('ix_human_evaluations_experiment_submission_id'), table_name='human_evaluations')
    op.drop_table('human_evaluations')
    op.drop_index(op.f('ix_experiment_attempts_experiment_submission_id'), table_name='experiment_attempts')
    op.drop_table('experiment_attempts')
    op.drop_index('ix_adversarial_experiment', table_name='adversarial_cases')
    op.drop_table('adversarial_cases')
    op.drop_index(op.f('ix_experiment_submissions_experiment_id'), table_name='experiment_submissions')
    op.drop_index(op.f('ix_experiment_submissions_submission_id'), table_name='experiment_submissions')
    op.drop_table('experiment_submissions')
    op.drop_constraint('ck_llm_run_generation_size', 'llm_grading_runs', type_='check')
    op.drop_index('ix_llm_grading_runs_experiment_id', table_name='llm_grading_runs')
    op.drop_constraint('fk_llm_run_experiment', 'llm_grading_runs', type_='foreignkey')
    op.drop_column('llm_grading_runs', 'generation_config')
    op.drop_column('llm_grading_runs', 'experiment_id')
    op.drop_index('ix_experiments_assignment_created', table_name='grading_experiments')
    op.drop_index('ix_experiments_status', table_name='grading_experiments')
    op.drop_table('grading_experiments')
    if op.get_bind().dialect.name == 'postgresql':
        op.execute('DROP FUNCTION grading_human_annotation_immutable()')
