import pytest

from tests.observability.constants import KUBEVIRT_STR_LOWER
from utilities.constants import PENDING_STR, TIMEOUT_10MIN, WARNING_STR
from utilities.monitoring import validate_alerts


class TestVirtHandlerDaemonSet:
    @pytest.mark.parametrize(
        "alert_tested",
        [
            pytest.param(
                {
                    "alert_name": "VirtHandlerDaemonSetRolloutFailing",
                    "labels": {
                        "severity": WARNING_STR,
                        "operator_health_impact": WARNING_STR,
                        "kubernetes_operator_component": KUBEVIRT_STR_LOWER,
                    },
                    "state": PENDING_STR,
                    "check_alert_cleaned": True,
                },
                marks=pytest.mark.polarion("CNV-3814"),
            ),
        ],
        indirect=True,
    )
    def test_alert_virt_handler(
        self,
        prometheus,
        alert_tested,
        disabled_virt_operator,
        virt_handler_daemonset_with_bad_image,
    ):
        validate_alerts(
            prometheus=prometheus,
            alert_dict=alert_tested,
            timeout=TIMEOUT_10MIN,
        )
