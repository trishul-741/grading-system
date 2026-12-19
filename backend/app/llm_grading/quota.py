"""Provider cooldown coordination shared by grading and test generation."""

import hashlib
import json

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.models.llm_grading import LLMProviderQuota


def quota_scope(settings) -> str:
    return hashlib.sha256(json.dumps([
        settings.provider, settings.base_url.rstrip("/"), settings.api_key.get_secret_value(),
    ]).encode()).hexdigest()


def lock_provider_quota(db, scope):
    query = select(LLMProviderQuota).where(LLMProviderQuota.scope_key == scope).with_for_update().execution_options(populate_existing=True)
    quota = db.scalar(query)
    if quota is None:
        try:
            with db.begin_nested():
                db.add(LLMProviderQuota(scope_key=scope))
                db.flush()
        except IntegrityError:
            pass
        quota = db.scalar(query)
    return quota
