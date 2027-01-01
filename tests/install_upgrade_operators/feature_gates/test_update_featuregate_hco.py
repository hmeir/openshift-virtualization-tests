import pytest
from ocp_resources.kubevirt import KubeVirt

from tests.install_upgrade_operators.constants import (
    DEVELOPER_CONFIGURATION,
    DISABLE_MDEV_CONFIGURATION,
    FEATUREGATES,
    FG_ENABLED,
)
from utilities.hco import ResourceEditorValidateHCOReconcile


@pytest.fixture()
def enabled_fg_disble_mdev_scope_class(
    hyperconverged_resource_scope_class,
):
    with ResourceEditorValidateHCOReconcile(
        patches={
            hyperconverged_resource_scope_class: {
                "spec": {FEATUREGATES: {DISABLE_MDEV_CONFIGURATION: FG_ENABLED}}
            }
        },
        list_resource_reconcile=[KubeVirt],
        wait_for_reconcile_post_update=True,
    ):
        yield


@pytest.mark.polarion("CNV-10091")
def test_enable_fg_disble_mdev_config_hco(
    enabled_fg_disble_mdev_scope_class, hco_spec, kubevirt_resource
):
    actual_value = hco_spec[FEATUREGATES][DISABLE_MDEV_CONFIGURATION]
    assert (
        actual_value
    ), f"Current HCO featuregate value: {actual_value}, expected: {FG_ENABLED}"

    enabled_featuregates = kubevirt_resource.instance.spec["configuration"][
        DEVELOPER_CONFIGURATION
    ][FEATUREGATES]
    assert (
        "DisableMDEVConfiguration" in enabled_featuregates
    ), f"Current Kubevirt featuregate value: {enabled_featuregates}, expected: {FG_ENABLED}"
