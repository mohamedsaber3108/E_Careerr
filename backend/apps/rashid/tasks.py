"""Celery tasks for Rashid proactive coaching."""
import logging
from celery import shared_task
from django.contrib.auth import get_user_model

logger = logging.getLogger(__name__)


@shared_task(name='apps.rashid.tasks.build_knowledge_base')
def build_knowledge_base(kinds=None, reason: str = "") -> dict:
    """Full knowledge-base build (every record) outside the web request. Needs the `rashid_kb_builder` switch."""
    import json

    from apps.core.audit import record
    from apps.core.flags import is_enabled
    from apps.rashid.brain import kb_builder

    if not is_enabled(kb_builder.FLAG_KEY, default=False):
        return {"skipped": "feature_disabled"}
    result = kb_builder.build(kinds or None)
    record(action="rashid.kb.build", target="kb:" + ",".join(result), result="allowed",
           reason=(reason or json.dumps(result))[:500])
    return result


@shared_task(name='apps.rashid.tasks.purge_reaction_log')
def purge_reaction_log() -> int:
    """Spec 11: delete old rows of the reaction log (event names per user; the caps need only recent rows)."""
    from apps.rashid import reactions

    deleted = reactions.purge_log()
    logger.info("rashid_reaction_log_purged deleted=%s", deleted)
    return deleted


@shared_task(name='apps.rashid.tasks.check_all_user_triggers')
def check_all_user_triggers():
    """Check all active users for proactive coaching triggers."""
    from apps.core.flags import is_enabled

    if not is_enabled("rashid"):
        return {"skipped": "feature_disabled"}
    from .proactive_service import proactive_rashid_service

    User = get_user_model()
    active_users = User.objects.filter(is_active=True).values_list('id', flat=True)

    sent = 0
    for user_id in active_users:
        try:
            triggers = proactive_rashid_service.check_user_triggers(user_id)
            for trigger in triggers:
                proactive_rashid_service.create_notification_record(
                    user_id=user_id,
                    trigger_type=trigger['type'],
                    message=trigger['message'],
                    context=trigger['context'],
                )
                sent += 1
        except Exception:
            logger.exception("Error checking triggers for user %s", user_id)

    logger.info("Proactive Rashid: sent %d notifications", sent)
    return sent
