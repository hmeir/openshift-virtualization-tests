import pytest
from ocp_resources.resource import Resource
from ocp_resources.virtual_machine_cluster_instance_types import (
    VirtualMachineClusterInstancetype,
)
from ocp_resources.virtual_machine_cluster_preferences import (
    VirtualMachineClusterPreference,
)
from ocp_utilities.infra import cluster_resource

from tests.infrastructure.instance_types.utils import (
    VirtualMachineClusterPreferenceForTest,
)
from tests.utils import VirtualMachineClusterInstanceTypeForTest

COMMON_INSTANCETYPE_SELECTOR = (
    f"{Resource.ApiGroup.APP_KUBERNETES_IO}/name=common-instancetypes"
)


@pytest.fixture(scope="class")
def cluster_instance_type_for_test_scope_class(common_instance_type_param_dict):
    return cluster_resource(VirtualMachineClusterInstanceTypeForTest)(
        **common_instance_type_param_dict
    )


@pytest.fixture(scope="class")
def vm_cluster_preference_for_test(common_vm_preference_param_dict):
    return cluster_resource(VirtualMachineClusterPreferenceForTest)(
        **common_vm_preference_param_dict
    )


@pytest.fixture(scope="session")
def base_vm_cluster_preferences():
    return list(
        cluster_resource(VirtualMachineClusterPreference).get(
            label_selector=COMMON_INSTANCETYPE_SELECTOR,
        )
    )


@pytest.fixture(scope="session")
def base_vm_cluster_instancetypes():
    return list(
        cluster_resource(VirtualMachineClusterInstancetype).get(
            label_selector=COMMON_INSTANCETYPE_SELECTOR,
        )
    )
