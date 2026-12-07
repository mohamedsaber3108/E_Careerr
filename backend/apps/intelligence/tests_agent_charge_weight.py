"""Review finding 1: the agent run is charged at the same weight the request-time check uses (rashid_message)."""
from types import SimpleNamespace
from unittest.mock import patch

import pytest


@pytest.mark.django_db
def test_agent_run_charge_uses_the_rashid_message_weight():
    from pydantic_ai.models.function import FunctionModel

    from apps.intelligence.gateway.agent_usage import record_run
    from apps.payments import ai_credits

    seen = []
    real_cost = ai_credits.cost_of
    with patch("apps.payments.ai_credits.cost_of", side_effect=lambda a: (seen.append(a), real_cost(a))[1]), \
            patch("apps.payments.ai_credits._active", return_value=True), \
            patch("apps.payments.ai_credits._user", return_value=None):
        record_run(SimpleNamespace(model=FunctionModel(lambda m, i: None)),
                   SimpleNamespace(usage=SimpleNamespace(input_tokens=1, output_tokens=1)),
                   task="chat", feature="rashid_agent", user_id=1)
    assert seen == ["rashid_message"]
