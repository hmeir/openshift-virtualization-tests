import logging

import pytest
from ocp_resources.kubevirt import KubeVirt

from tests.virt.utils import append_feature_gate_to_hco
from utilities.hco import update_hco_annotations

LOGGER = logging.getLogger(__name__)


@pytest.fixture(scope="module")
def enabled_vm_live_update_features_featuregate(
    admin_client,
    hco_namespace,
    hyperconverged_resource_scope_module,
    kubevirt_feature_gates_scope_module,
):
    kubevirt_feature_gates_scope_module.append("VMLiveUpdateFeatures")
    with append_feature_gate_to_hco(
        feature_gate=kubevirt_feature_gates_scope_module,
        resource=hyperconverged_resource_scope_module,
        client=admin_client,
        namespace=hco_namespace,
    ):
        yield


@pytest.fixture(scope="module")
def enabled_live_update_vm_rollout_strategy(
    hyperconverged_resource_scope_module,
):
    with update_hco_annotations(
        resource=hyperconverged_resource_scope_module,
        path="vmRolloutStrategy",
        value="LiveUpdate",
        resource_list=[KubeVirt],
    ):
        yield


@pytest.fixture(scope="module")
def smbios_from_kubevirt_config(kubevirt_config_scope_module):
    """Extract SMBIOS default from kubevirt CR."""
    return kubevirt_config_scope_module["smbios"]
