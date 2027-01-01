import logging

import pytest

from tests.install_upgrade_operators.product_install.constants import (
    HCO_NOT_INSTALLED_ALERT,
)
from utilities.constants import (
    CRITICAL_STR,
)
from utilities.hco import wait_for_hco_conditions
from utilities.infra import wait_for_pods_running
from utilities.monitoring import (
    validate_alert_cnv_labels,
    wait_for_alert,
    wait_for_firing_alert_clean_up,
)

CNV_INSTALLATION_TEST = "test_cnv_installation"
CNV_ALERT_CLEANUP_TEST = "test_cnv_installation_alert_cleanup"
LOGGER = logging.getLogger(__name__)


@pytest.mark.install
@pytest.mark.polarion("CNV-10072")
@pytest.mark.order(before=CNV_INSTALLATION_TEST)
def test_cnv_installation_without_hco_cr(
    prometheus,
    cnv_version_to_install,
    installed_openshift_virtualization,
):
    alerts = wait_for_alert(prometheus=prometheus, alert=HCO_NOT_INSTALLED_ALERT)
    validate_alert_cnv_labels(
        alerts=alerts,
        labels={
            "severity": "info",
            "operator_health_impact": CRITICAL_STR,
        },
    )


@pytest.mark.install
@pytest.mark.polarion("CNV-9311")
@pytest.mark.dependency(name=CNV_INSTALLATION_TEST)
def test_cnv_installation(
    admin_client, cnv_version_to_install, created_cnv_namespace, created_hco_cr
):
    wait_for_hco_conditions(
        admin_client=admin_client, hco_namespace=created_cnv_namespace
    )
    current_hco_version = created_hco_cr.instance.status.versions[0]["version"]
    assert cnv_version_to_install == current_hco_version, (
        f"Expected hco version: {cnv_version_to_install}. Actual "
        f"version: {current_hco_version}"
    )
    wait_for_pods_running(admin_client=admin_client, namespace=created_cnv_namespace)


@pytest.mark.install
@pytest.mark.polarion("CNV-10074")
@pytest.mark.order(after=CNV_INSTALLATION_TEST)
@pytest.mark.dependency(name=CNV_ALERT_CLEANUP_TEST)
def test_cnv_installation_alert_cleanup(prometheus):
    wait_for_firing_alert_clean_up(
        prometheus=prometheus, alert_name=HCO_NOT_INSTALLED_ALERT
    )
