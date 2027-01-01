import pytest
from ocp_resources.virtual_machine_cluster_instance_types import (
    VirtualMachineClusterInstancetype,
)
from ocp_utilities.infra import cluster_resource

from tests.infrastructure.instance_types.utils import assert_mismatch_vendor_label
from utilities.constants import Images
from utilities.virt import VirtualMachineForTests, running_vm


@pytest.fixture(scope="session")
def skip_if_no_huge_pages(workers):
    if not any(
        [
            worker.instance.status.allocatable["hugepages-2Mi"] == "2Gi"
            for worker in workers
        ]
    ):
        pytest.skip("Only run on a Cluster with node that has enough huge pages")


@pytest.mark.sno
@pytest.mark.post_upgrade
@pytest.mark.gating
@pytest.mark.polarion("CNV-10358")
def test_common_instancetype_vendor_labels(base_vm_cluster_instancetypes):
    assert_mismatch_vendor_label(resources_list=base_vm_cluster_instancetypes)


@pytest.mark.tier3
@pytest.mark.polarion("CNV-10387")
def test_cx1_instancetype_profile(
    skip_if_no_huge_pages, unprivileged_client, namespace
):
    with cluster_resource(VirtualMachineForTests)(
        client=unprivileged_client,
        name="rhel-vm-with-cx1",
        namespace=namespace.name,
        image=Images.Rhel.RHEL9_REGISTRY_GUEST_IMG,
        vm_instance_type=VirtualMachineClusterInstancetype(name="cx1.medium"),
    ) as vm:
        running_vm(vm=vm, wait_for_interfaces=False, check_ssh_connectivity=False)


@pytest.mark.tier3
@pytest.mark.polarion("CNV-10400")
def test_gn1_instancetype_profile(skip_if_no_gpu_node, unprivileged_client, namespace):
    with cluster_resource(VirtualMachineForTests)(
        client=unprivileged_client,
        name="rhel-vm-with-gn1",
        namespace=namespace.name,
        image=Images.Rhel.RHEL9_REGISTRY_GUEST_IMG,
        vm_instance_type=VirtualMachineClusterInstancetype(name="gn1.xlarge"),
    ) as vm:
        running_vm(vm=vm, wait_for_interfaces=False, check_ssh_connectivity=False)
