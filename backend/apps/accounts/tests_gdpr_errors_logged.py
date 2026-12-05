"""
A failing GDPR export must leave a trace in the log (CAR-021). Before, the
inner bare except swallowed the second error silently.
"""
from unittest.mock import patch

import pytest

from apps.accounts import tasks_gdpr


@pytest.mark.django_db
def test_export_of_missing_request_is_logged():
    with patch.object(tasks_gdpr, "logger") as log:
        tasks_gdpr.generate_data_export(987654321)
    assert log.error.called
    warned = [c.args[0] for c in log.warning.call_args_list]
    assert "could not mark data export request as failed" in warned
