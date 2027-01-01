import logging

import pytest
from ocp_utilities.monitoring import Prometheus
from timeout_sampler import TimeoutExpiredError, TimeoutSampler

from tests.observability.constants import PDB_ALERT_NAME
from utilities.constants import TIMEOUT_2MIN, TIMEOUT_5SEC

LOGGER = logging.getLogger(__name__)


def verify_pdb_alert_silenced(prometheus: Prometheus):
    samples = TimeoutSampler(
        wait_timeout=TIMEOUT_2MIN,
        sleep=TIMEOUT_5SEC,
        func=prometheus.get_alerts_by_state,
        alert_name=PDB_ALERT_NAME,
        state="pending",
    )
    try:
        for sample in samples:
            if not sample:
                return
    except TimeoutExpiredError:
        LOGGER.error(f"Alert {PDB_ALERT_NAME} did not get silenced.")
        raise


class TestPdbAlertSilenced:
    @pytest.mark.parametrize(
        "pdb_alert_prometheus_rule",
        [
            pytest.param(PDB_ALERT_NAME, marks=pytest.mark.polarion("CNV-13117")),
        ],
        indirect=True,
    )
    def test_pod_disruption_budget_at_limit_alert_silenced(
        self, prometheus, multiple_vms_created_and_alert_triggered, alert_duration_until_firing_modified
    ):
        verify_pdb_alert_silenced(prometheus=prometheus)
