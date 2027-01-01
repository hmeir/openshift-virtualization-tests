from contextlib import contextmanager

from ocp_utilities.infra import cluster_resource

from utilities.constants import IPV4_STR
from utilities.network import (
    assert_ping_successful,
    compose_cloud_init_data_dict,
    get_ip_from_vm_or_virt_handler_pod,
)
from utilities.virt import VirtualMachineForTests, fedora_vm_body


@contextmanager
def create_vm_for_jumbo_test(
    index,
    namespace_name,
    client,
    cloud_init_data=None,
    networks=None,
    node_selector=None,
):
    vm_name = f"vm-jumbo-pod-{index}"

    with cluster_resource(VirtualMachineForTests)(
        namespace=namespace_name,
        name=vm_name,
        body=fedora_vm_body(name=vm_name),
        node_selector=node_selector,
        cloud_init_data=cloud_init_data,
        networks=networks,
        interfaces=networks.keys() if networks else None,
        client=client,
    ) as vm:
        yield vm


def cloud_init_data_for_secondary_traffic(index):
    network_data_data = {
        "ethernets": {
            "eth1": {"addresses": [f"10.200.0.{index}/24"]},
        }
    }

    cloud_init_data = compose_cloud_init_data_dict(
        network_data=network_data_data,
    )
    return cloud_init_data


def get_destination_ip_address(destination_vm):
    dst_ip = get_ip_from_vm_or_virt_handler_pod(
        family=IPV4_STR,
        vm=destination_vm,
    )
    assert dst_ip, f"Cannot get valid IP address from {destination_vm.name}."

    return dst_ip


def assert_jumbo_ping_successful(destination_vm, source_vm, packet_size):
    assert_ping_successful(
        src_vm=source_vm,
        dst_ip=get_destination_ip_address(destination_vm=destination_vm),
        packet_size=packet_size,
    )
