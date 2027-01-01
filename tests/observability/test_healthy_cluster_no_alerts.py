import pytest

from tests.observability.constants import SSP_ALERTS_LIST, VIRT_ALERTS_LIST
from tests.observability.utils import (
    SSP_COMMON_TEMPLATES_MODIFICATION_REVERTED,
    SSP_HIGH_RATE_REJECTED_VMS,
    verify_no_listed_alerts_on_cluster,
)


@pytest.mark.polarion("CNV-7610")
def test_no_virt_alerts_on_healthy_cluster(
    prometheus,
):
    verify_no_listed_alerts_on_cluster(
        prometheus=prometheus, alerts_list=VIRT_ALERTS_LIST
    )


@pytest.mark.polarion("CNV-7612")
def test_no_ssp_alerts_on_healthy_cluster(
    prometheus,
):
    verify_no_listed_alerts_on_cluster(
        prometheus=prometheus, alerts_list=SSP_ALERTS_LIST
    )


@pytest.mark.parametrize(
    "modified_metrics_timer, alert",
    [
        pytest.param(
            "kubevirt_ssp_common_templates_restored_increase",
            SSP_COMMON_TEMPLATES_MODIFICATION_REVERTED,
            marks=pytest.mark.polarion("CNV-8097"),
        ),
        pytest.param(
            "kubevirt_ssp_template_validator_rejected_increase",
            SSP_HIGH_RATE_REJECTED_VMS,
            marks=pytest.mark.polarion("CNV-8098"),
        ),
    ],
    indirect=["modified_metrics_timer"],
)
def test_no_additional_ssp_alerts_on_healthy_cluster(
    prometheus,
    paused_ssp_operator,
    modified_metrics_timer,
    alert,
):
    verify_no_listed_alerts_on_cluster(prometheus=prometheus, alerts_list=[alert])
