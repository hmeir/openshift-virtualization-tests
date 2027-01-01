import pytest
from ocp_resources.virtual_machine_cluster_instance_types import (
    VirtualMachineClusterInstancetype,
)
from ocp_resources.virtual_machine_cluster_preferences import (
    VirtualMachineClusterPreference,
)
from ocp_utilities.infra import cluster_resource

from tests.observability.metrics.constants import (
    EXPECTED_CLUSTER_INSTANCE_TYPE_LABELS,
    EXPECTED_NAMESPACE_INSTANCE_TYPE_LABELS,
    INSTANCE_TYPE_STR,
    KUBEVIRT_VMI_PHASE_COUNT,
    KUBEVIRT_VMI_PHASE_COUNT_STR,
    PREFERENCE_STR,
)
from tests.observability.metrics.utils import (
    assert_instancetype_labels,
    wait_for_prometheus_query_result_matches_expected_value,
    wait_for_prometheus_query_result_node_value_update,
)
from utilities.constants import OS_FLAVOR_RHEL, TIMEOUT_5MIN, Images
from utilities.virt import VirtualMachineForTests, migrate_vm_and_verify, running_vm


@pytest.fixture(scope="class")
def rhel_vm_with_cluster_instance_type_and_preference(namespace, unprivileged_client):
    with cluster_resource(VirtualMachineForTests)(
        name="rhel-vm-with-clustertype-resources",
        image=Images.Rhel.RHEL9_REGISTRY_GUEST_IMG,
        namespace=namespace.name,
        client=unprivileged_client,
        vm_instance_type=VirtualMachineClusterInstancetype(
            name=EXPECTED_CLUSTER_INSTANCE_TYPE_LABELS[INSTANCE_TYPE_STR]
        ),
        vm_preference=VirtualMachineClusterPreference(
            name=EXPECTED_CLUSTER_INSTANCE_TYPE_LABELS[PREFERENCE_STR]
        ),
        os_flavor=OS_FLAVOR_RHEL,
    ) as vm:
        running_vm(
            vm=vm,
            wait_for_interfaces=False,
            ssh_timeout=TIMEOUT_5MIN,
            wait_for_cloud_init=True,
        )
        yield vm


@pytest.fixture(scope="class")
def migrated_instance_type_vm(
    prometheus, rhel_vm_with_cluster_instance_type_and_preference
):
    before_migration_node = (
        rhel_vm_with_cluster_instance_type_and_preference.vmi.node.name
    )
    migrate_vm_and_verify(vm=rhel_vm_with_cluster_instance_type_and_preference)
    wait_for_prometheus_query_result_node_value_update(
        prometheus=prometheus,
        query=KUBEVIRT_VMI_PHASE_COUNT_STR,
        node=before_migration_node,
    )


@pytest.fixture(scope="class")
def updated_kubevirt_vmi_phase_count_metric_with_cluster_instancetype_vm(
    prometheus, rhel_vm_with_cluster_instance_type_and_preference
):
    return wait_for_prometheus_query_result_matches_expected_value(
        prometheus=prometheus,
        query=KUBEVIRT_VMI_PHASE_COUNT.format(
            node_name=rhel_vm_with_cluster_instance_type_and_preference.vmi.node.name,
            instance_type=EXPECTED_CLUSTER_INSTANCE_TYPE_LABELS[INSTANCE_TYPE_STR],
            preference=EXPECTED_CLUSTER_INSTANCE_TYPE_LABELS[PREFERENCE_STR],
        ),
        expected_value="1",
    )


@pytest.fixture()
def updated_kubevirt_vmi_phase_count_metric_with_instancetype_vm(
    prometheus,
    running_rhel_vm_with_instance_type_and_preference,
):
    return wait_for_prometheus_query_result_matches_expected_value(
        prometheus=prometheus,
        query=KUBEVIRT_VMI_PHASE_COUNT.format(
            node_name=running_rhel_vm_with_instance_type_and_preference.vmi.node.name,
            instance_type=EXPECTED_NAMESPACE_INSTANCE_TYPE_LABELS[INSTANCE_TYPE_STR],
            preference=EXPECTED_NAMESPACE_INSTANCE_TYPE_LABELS[PREFERENCE_STR],
        ),
        expected_value="1",
    )


@pytest.fixture(scope="class")
def running_rhel_vm_with_instance_type_and_preference(
    rhel_vm_with_instance_type_and_preference,
):
    return running_vm(vm=rhel_vm_with_instance_type_and_preference)


class TestInstanceType:
    @pytest.mark.polarion("CNV-10181")
    def test_verify_instancetype_labels(
        self,
        prometheus,
        rhel_vm_with_cluster_instance_type_and_preference,
        updated_kubevirt_vmi_phase_count_metric_with_cluster_instancetype_vm,
    ):
        assert_instancetype_labels(
            prometheus_output=updated_kubevirt_vmi_phase_count_metric_with_cluster_instancetype_vm,
            expected_labels=EXPECTED_CLUSTER_INSTANCE_TYPE_LABELS,
        )

    @pytest.mark.polarion("CNV-10182")
    def test_verify_migrated_instancetype_labels(
        self,
        prometheus,
        rhel_vm_with_cluster_instance_type_and_preference,
        migrated_instance_type_vm,
        updated_kubevirt_vmi_phase_count_metric_with_cluster_instancetype_vm,
    ):
        assert_instancetype_labels(
            prometheus_output=updated_kubevirt_vmi_phase_count_metric_with_cluster_instancetype_vm,
            expected_labels=EXPECTED_CLUSTER_INSTANCE_TYPE_LABELS,
        )

    @pytest.mark.parametrize(
        "common_instance_type_param_dict, common_vm_preference_param_dict",
        [
            pytest.param(
                {
                    "name": "basic",
                    "preferred_cpu_topology_value": 1,
                    "memory_requests": Images.Rhel.DEFAULT_MEMORY_SIZE,
                },
                {
                    "name": "basic-vm-preference",
                },
            ),
        ],
        indirect=True,
    )
    @pytest.mark.polarion("CNV-10274")
    @pytest.mark.order(after="test_verify_instancetype_labels")
    def test_verify_namespace_instancetype_labels(
        self,
        prometheus,
        rhel_vm_with_instance_type_and_preference,
        updated_kubevirt_vmi_phase_count_metric_with_instancetype_vm,
    ):
        assert_instancetype_labels(
            prometheus_output=updated_kubevirt_vmi_phase_count_metric_with_instancetype_vm,
            expected_labels=EXPECTED_NAMESPACE_INSTANCE_TYPE_LABELS,
        )
