import logging
import re
import shlex
import time

from ocp_resources.utils import TimeoutExpiredError, TimeoutSampler
from ocp_utilities.infra import cluster_resource

from tests.network.utils import update_cloud_init_extra_user_data
from utilities import console
from utilities.constants import (
    KUBEMACPOOL_MAC_CONTROLLER_MANAGER,
    LINUX_BRIDGE,
    NODE_TYPE_WORKER_LABEL,
    TIMEOUT_1MIN,
    TIMEOUT_5SEC,
)
from utilities.infra import get_pod_by_name_prefix, run_virtctl_command
from utilities.network import (
    IfaceNotFound,
    compose_cloud_init_data_dict,
    get_vmi_ip_v4_by_name,
    network_device,
)
from utilities.virt import (
    VirtualMachineForTests,
    fedora_vm_body,
    migrate_vm_and_verify,
    running_vm,
)

LOGGER = logging.getLogger(__name__)

NETWORK_MANAGER_UNMANAGE_RUNCMD = [
    'sudo echo -e "[main]\nno-auto-default=*\nignore-carrier=*" > /etc/NetworkManager/conf.d/no-nm-ownership.conf',
    "sudo systemctl restart NetworkManager",
]
IPV4_ADDRESS_SUBNET_PREFIX_LENGTH = 24


def check_hot_plugged_interface_in_vmi(vmi, interface_name):
    vmi_spec = vmi.instance.spec
    if list(
        filter(
            lambda hot_plugged_network: (hot_plugged_network["name"] == interface_name),
            vmi_spec.networks,
        )
    ) and list(
        filter(
            lambda hot_plugged_interface: (
                hot_plugged_interface["name"] == interface_name
            ),
            vmi_spec.domain.devices.interfaces,
        )
    ):
        return True


def wait_for_interface_hot_plug_completion(vmi, interface_name):
    try:
        for sample in TimeoutSampler(
            wait_timeout=TIMEOUT_1MIN,
            sleep=TIMEOUT_5SEC,
            func=check_hot_plugged_interface_in_vmi,
            vmi=vmi,
            interface_name=interface_name,
        ):
            if sample:
                return

    except TimeoutExpiredError:
        vmi_spec = vmi.instance.spec
        LOGGER.error(
            f"Hot-plugged interface {interface_name} not updated in VMI {vmi.name} spec.\n"
            f"VMI networks: {vmi_spec.network}\n"
            f"VMI interface: {vmi_spec.domain.devices.interfaces}"
        )
        raise


def create_vm_with_secondary_interface_on_setup(
    namespace,
    client,
    bridge_nad,
    vm_name,
    ipv4_address_subnet_prefix,
    ipv4_address_suffix,
):
    networks = {bridge_nad.name: bridge_nad.name}
    cloud_init_data = compose_cloud_init_data_dict(
        network_data={
            "ethernets": {
                "eth1": {
                    "addresses": [
                        f"{ipv4_address_subnet_prefix}.{ipv4_address_suffix}/{IPV4_ADDRESS_SUBNET_PREFIX_LENGTH}"
                    ]
                }
            }
        }
    )
    cloud_init_data["userData"] = {}
    update_cloud_init_extra_user_data(
        cloud_init_data=cloud_init_data["userData"],
        cloud_init_extra_user_data={"runcmd": NETWORK_MANAGER_UNMANAGE_RUNCMD},
    )

    with cluster_resource(VirtualMachineForTests)(
        namespace=namespace.name,
        name=vm_name,
        body=fedora_vm_body(name=vm_name),
        networks=networks,
        interfaces=networks.keys(),
        cloud_init_data=cloud_init_data,
        client=client,
    ) as vm:
        running_vm(vm=vm, wait_for_cloud_init=True)
        yield vm


def hot_plug_interface(
    vm_name, hot_plugged_interface_name, net_attach_def_name, namespace_name
):
    hot_plug_command = shlex.split(
        f"addinterface {vm_name} "
        f"--name {hot_plugged_interface_name} "
        f"--network-attachment-definition-name {net_attach_def_name}"
    )
    res, _, _ = run_virtctl_command(command=hot_plug_command, namespace=namespace_name)
    assert res


def hot_unplug_interface(vm_name, hot_plugged_interface_name, namespace_name):
    hot_unplug_command = shlex.split(
        f"removeinterface {vm_name} --name {hot_plugged_interface_name}"
    )
    res, _, _ = run_virtctl_command(
        command=hot_unplug_command, namespace=namespace_name
    )
    assert res


def create_bridge_interface_for_hot_plug(
    bridge_name,
    bridge_port,
    mtu=None,
):
    with network_device(
        interface_type=LINUX_BRIDGE,
        nncp_name=f"{bridge_name}-nncp",
        interface_name=bridge_name,
        ports=[bridge_port],
        ipv4_enable=True,
        ipv4_dhcp=True,
        node_selector_labels=NODE_TYPE_WORKER_LABEL,
        mtu=mtu,
    ) as br:
        yield br


def set_secondary_static_ip_address(vm, ipv4_address, vmi_interface):
    guest_vm_interface = get_guest_vm_interface_name_by_vmi_interface_name(
        vm=vm,
        vm_interface_name=vmi_interface,
    )
    console_command = f"sudo ip addr add {ipv4_address}/{IPV4_ADDRESS_SUBNET_PREFIX_LENGTH} dev {guest_vm_interface}"
    LOGGER.info(f"Sending command to {vm.name} console: '{console_command}'")
    with console.Fedora(vm=vm) as vm_console:
        vm_console.sendline(console_command)

    # Verify the IP address was set successfully.
    # The function fails on timeout if the interface or its address are not found,
    # so there's no need to check its return code.
    hot_plugged_interface_ip = get_vmi_ip_v4_by_name(vm=vm, name=vmi_interface)
    LOGGER.info(
        f"{vm.name}/{vmi_interface} set with IP address {hot_plugged_interface_ip}"
    )


def hot_plug_interface_and_set_address(
    vm,
    hot_plugged_interface_name,
    net_attach_def_name,
    ipv4_address,
):
    hot_plug_interface(
        vm_name=vm.name,
        hot_plugged_interface_name=hot_plugged_interface_name,
        net_attach_def_name=net_attach_def_name,
        namespace_name=vm.namespace,
    )
    wait_for_interface_hot_plug_completion(
        vmi=vm.vmi, interface_name=hot_plugged_interface_name
    )
    migrate_vm_and_verify(vm=vm)

    set_secondary_static_ip_address(
        vm=vm,
        ipv4_address=ipv4_address,
        vmi_interface=hot_plugged_interface_name,
    )


def get_guest_vm_interface_name_by_vmi_interface_name(vm, vm_interface_name):
    vmi_interfaces = vm.vmi.interfaces
    for interface in vmi_interfaces:
        if interface["name"] == vm_interface_name:
            return interface["interfaceName"]
    raise IfaceNotFound(name=vm_interface_name)


def create_vm_for_hot_plug(
    namespace_name,
    vm_name,
    client,
):
    cloud_init_data = {"userData": {}}
    update_cloud_init_extra_user_data(
        cloud_init_data=cloud_init_data["userData"],
        cloud_init_extra_user_data={"runcmd": NETWORK_MANAGER_UNMANAGE_RUNCMD},
    )

    with cluster_resource(VirtualMachineForTests)(
        namespace=namespace_name,
        name=vm_name,
        body=fedora_vm_body(name=vm_name),
        client=client,
        cloud_init_data=cloud_init_data,
    ) as vm:
        running_vm(vm=vm, wait_for_cloud_init=True)
        yield vm


def check_mac_released(
    kubemacpool_controller_log,
    interface_mac_address,
):
    if re.search(
        rf"(?=.*released [a ]*mac)(?=.*{interface_mac_address})",
        kubemacpool_controller_log,
        re.MULTILINE,
    ):
        return True


def search_hot_plugged_interface_in_vm(vm, interface_name):
    vm_interfaces = vm.instance.spec.template.spec.domain.devices.get("interfaces", [])
    if len(vm_interfaces) < 2:
        LOGGER.error(f"VM {vm.name} has only primary interface.")
        raise IfaceNotFound(name=interface_name)

    for interface in vm_interfaces:
        if interface and interface.name == interface_name:
            return interface

    raise IfaceNotFound(name=interface_name)


def get_kubemacpool_controller_log(
    client,
    namespace_name,
    log_start_time,
):
    kmp_controller_pod = get_pod_by_name_prefix(
        dyn_client=client,
        pod_prefix=KUBEMACPOOL_MAC_CONTROLLER_MANAGER,
        namespace=namespace_name,
    )

    # Instead of getting the entire log of the kubemacpool-mac-controller-manager pod, get only the relevant part,
    # with an extra buffer of 10 seconds (to make sure no valid data was missed).
    required_log_duration = round(time.time() - log_start_time + 10)
    return kmp_controller_pod.log(
        container="manager", since_seconds=required_log_duration
    )


def get_primary_and_hot_plugged_mac_addresses(vm, hot_plugged_interface):
    primary_interface = vm.instance.spec.template.spec.domain.devices.interfaces[0]
    hot_plugged_interface_mac = search_hot_plugged_interface_in_vm(
        vm=vm,
        interface_name=hot_plugged_interface,
    ).macAddress
    return [
        {primary_interface.name: primary_interface.macAddress},
        {hot_plugged_interface: hot_plugged_interface_mac},
    ]
