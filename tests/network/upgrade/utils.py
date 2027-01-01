import logging

from ocp_resources.node_network_state import NodeNetworkState
from ocp_resources.utils import TimeoutExpiredError, TimeoutSampler

from utilities.constants import TIMEOUT_1MIN, TIMEOUT_5SEC
from utilities.network import IfaceNotFound


LOGGER = logging.getLogger(__name__)


def assert_bridge_and_vms_on_same_node(vm_a, vm_b, bridge):
    for vm in [vm_a, vm_b]:
        assert vm.vmi.node.name == bridge.node_selector


def assert_node_is_marked_by_bridge(bridge_nad, vm):
    for bridge_annotation in bridge_nad.instance.metadata.annotations.values():
        assert bridge_annotation in vm.vmi.node.instance.status.capacity.keys()
        assert bridge_annotation in vm.vmi.node.instance.status.allocatable.keys()


def assert_nmstate_bridge_creation(bridge):
    bridge_name = bridge.bridge_name

    # Although the bridge interface was already created, the NodeNetworkState resource takes some time to be updated.
    sampler = TimeoutSampler(
        wait_timeout=TIMEOUT_1MIN,
        sleep=TIMEOUT_5SEC,
        func=lambda: NodeNetworkState(name=bridge.node_selector).get_interface(
            name=bridge_name
        ),
    )
    try:
        for sample in sampler:
            if sample:
                break
    except TimeoutExpiredError:
        LOGGER.error(f"Bridge {bridge_name} not found in NNS.")
        raise


def assert_label_in_namespace(labeled_namespace, label_key, expected_label_value):
    namespace_labels = labeled_namespace.labels
    assert namespace_labels[label_key] == expected_label_value, (
        f"Namespace {labeled_namespace.name} should have label {label_key} "
        f"set to {expected_label_value}. Actual labels:\n{labeled_namespace.labels}."
    )


def search_interface_in_vm(vm, interface_name):
    for interface in vm.instance.spec.template.spec.domain.devices.interfaces:
        if interface.name == interface_name:
            return interface

    raise IfaceNotFound(name=interface_name)
