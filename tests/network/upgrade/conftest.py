import shlex

import pytest
from ocp_utilities.infra import cluster_resource

from utilities.constants import (
    KMP_DISABLED_LABEL,
    KMP_VM_ASSIGNMENT_LABEL,
    LINUX_BRIDGE,
    UpgradeStreams,
)
from utilities.infra import create_ns, run_virtctl_command
from utilities.network import cloud_init, network_nad
from utilities.virt import (
    VirtualMachineForTests,
    fedora_vm_body,
    migrate_vm_and_verify,
    running_vm,
)


NAD_MAC_SPOOF_NAME = "brspoofupgrade"


@pytest.fixture(scope="session")
def upgrade_linux_macspoof_nad(
    upgrade_namespace_scope_session,
):
    with network_nad(
        namespace=upgrade_namespace_scope_session,
        nad_type=LINUX_BRIDGE,
        nad_name=NAD_MAC_SPOOF_NAME,
        interface_name=NAD_MAC_SPOOF_NAME,
        macspoofchk=True,
        add_resource_name=False,
    ) as nad:
        yield nad


@pytest.fixture(scope="session")
def vm_nad_networks_data(upgrade_linux_macspoof_nad):
    return {upgrade_linux_macspoof_nad.name: upgrade_linux_macspoof_nad.name}


@pytest.fixture(scope="session")
def vma_upgrade_mac_spoof(
    worker_node1, unprivileged_client, upgrade_linux_macspoof_nad, vm_nad_networks_data
):
    name = "vma-macspoof"
    with cluster_resource(VirtualMachineForTests)(
        name=name,
        namespace=upgrade_linux_macspoof_nad.namespace,
        networks=vm_nad_networks_data,
        interfaces=sorted(vm_nad_networks_data.keys()),
        client=unprivileged_client,
        cloud_init_data=cloud_init(ip_address="10.200.0.1"),
        body=fedora_vm_body(name=name),
        node_selector=worker_node1.hostname,
        running=True,
    ) as vm:
        yield vm


@pytest.fixture(scope="session")
def vmb_upgrade_mac_spoof(
    worker_node1, unprivileged_client, upgrade_linux_macspoof_nad, vm_nad_networks_data
):
    name = "vmb-macspoof"
    with cluster_resource(VirtualMachineForTests)(
        name=name,
        namespace=upgrade_linux_macspoof_nad.namespace,
        networks=vm_nad_networks_data,
        interfaces=sorted(vm_nad_networks_data.keys()),
        client=unprivileged_client,
        cloud_init_data=cloud_init(ip_address="10.200.0.2"),
        body=fedora_vm_body(name=name),
        node_selector=worker_node1.hostname,
        running=True,
    ) as vm:
        yield vm


@pytest.fixture(scope="session")
def running_vma_upgrade_mac_spoof(vma_upgrade_mac_spoof):
    return running_vm(vm=vma_upgrade_mac_spoof)


@pytest.fixture(scope="session")
def running_vmb_upgrade_mac_spoof(vmb_upgrade_mac_spoof):
    return running_vm(vm=vmb_upgrade_mac_spoof)


@pytest.fixture(scope="session")
def namespace_with_disabled_kmp():
    yield from create_ns(
        name="kmp-disabled-ns",
        labels={KMP_VM_ASSIGNMENT_LABEL: KMP_DISABLED_LABEL},
    )


@pytest.fixture(scope="session")
def running_vm_with_bridge(
    unprivileged_client,
    upgrade_namespace_scope_session,
    upgrade_br1test_nad,
):
    name = "vm-bridge-connected"
    with cluster_resource(VirtualMachineForTests)(
        name=name,
        namespace=upgrade_namespace_scope_session.name,
        networks={upgrade_br1test_nad.name: upgrade_br1test_nad.name},
        interfaces=[upgrade_br1test_nad.name],
        client=unprivileged_client,
        body=fedora_vm_body(name=name),
    ) as vm:
        running_vm(vm=vm, wait_for_cloud_init=True)
        yield vm


@pytest.fixture(scope="class")
def hot_unplugged_interface_name(
    upgrade_br1test_nad,
    running_vm_with_bridge,
    upgrade_namespace_scope_session,
):
    res, _, _ = run_virtctl_command(
        command=shlex.split(
            f"removeinterface {running_vm_with_bridge.name} --name {upgrade_br1test_nad.name}"
        ),
        namespace=upgrade_namespace_scope_session.name,
    )
    assert res
    migrate_vm_and_verify(vm=running_vm_with_bridge)
    return upgrade_br1test_nad.name


@pytest.fixture()
def restarted_vm_for_post_upgrade_hot_unplug(running_vm_with_bridge):
    running_vm_with_bridge.restart(wait=True)
    return running_vm(vm=running_vm_with_bridge, wait_for_cloud_init=True)


@pytest.fixture(scope="session")
def skip_on_z_stream_upgrade(cnv_upgrade_stream):
    if cnv_upgrade_stream == UpgradeStreams.Z_STREAM:
        pytest.skip("This test should not run as part of Z-stream upgrade.")
