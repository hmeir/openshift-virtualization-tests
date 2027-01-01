import logging
import random
import shlex

import pytest
from ocp_resources.utils import TimeoutExpiredError, TimeoutSampler
from ocp_utilities.infra import cluster_resource
from pyhelper_utils.shell import run_ssh_commands

from tests.network.utils import assert_no_ping
from utilities import console
from utilities.constants import FLAT_OVERLAY_STR, TIMEOUT_5SEC, TIMEOUT_30SEC
from utilities.infra import create_ns
from utilities.network import (
    assert_ping_successful,
    compose_cloud_init_data_dict,
    get_vmi_ip_v4_by_name,
    network_nad,
)
from utilities.virt import (
    VirtualMachineForTests,
    fedora_vm_body,
    migrate_vm_and_verify,
    running_vm,
    vm_console_run_commands,
)

LOGGER = logging.getLogger(__name__)


pytestmark = pytest.mark.usefixtures(
    "skip_if_sno_cluster",
    "skip_if_no_multinic_nodes",
    "skip_if_not_ovn_cluster",
)

FLAT_L2_STR = "flat-l2"
FLAT_L2_BASIC_NAD_NAME = f"{FLAT_L2_STR}-nad"
FLAT_L2_BASIC_NETWORK_NAME = f"{FLAT_L2_STR}-network"
VMA_VMB = "vma-vmb"
FLAT_OVERLAY_VMA_VMB_NAD_NAME = f"{FLAT_L2_BASIC_NAD_NAME}-{VMA_VMB}"
FLAT_OVERLAY_VMA_VMB_NETWORK_NAME = f"{FLAT_L2_BASIC_NETWORK_NAME}-{VMA_VMB}"
FLAT_L2_PORT = random.randint(
    49152,
    65535,  # Pick a random port number from the private range.
)
MAX_ITERATIONS_SERVER_CLIENT = 20
LOG_FILE_NAME = "get_request_from_client.log"
HTTP_SUCCESS_RESPONSE_STR = "HTTP/1.1 200 OK"
GENEVE_HEADER = 16
UDP_HEADER = 8
IPV4_HEADER = 20
ETHERNET_HEADER = 14


def create_flat_overlay_vm(
    vm_name,
    namespace_name,
    nad_name,
    unprivileged_client,
    host_ip_suffix,
    worker_node_hostname=None,
):
    networks = {nad_name: nad_name}
    network_data = {
        "ethernets": {
            "eth1": {"addresses": [f"10.200.0.{host_ip_suffix}/24"]},
        }
    }
    cloud_init_data = compose_cloud_init_data_dict(network_data=network_data)
    with cluster_resource(VirtualMachineForTests)(
        namespace=namespace_name,
        name=vm_name,
        networks=networks,
        interfaces=networks.keys(),
        client=unprivileged_client,
        body=fedora_vm_body(name=vm_name),
        cloud_init_data=cloud_init_data,
        node_selector=worker_node_hostname,
    ) as vm:
        running_vm(vm=vm, wait_for_cloud_init=True)
        yield vm


@pytest.fixture(scope="module")
def flat_overlay_second_namespace(unprivileged_client):
    yield from create_ns(
        unprivileged_client=unprivileged_client,
        name="test-flat-overlay-second-namespace",
    )


@pytest.fixture(scope="module")
def flat_overlay_vma_vmb_nad(namespace):
    with network_nad(
        nad_type=FLAT_OVERLAY_STR,
        network_name=FLAT_OVERLAY_VMA_VMB_NETWORK_NAME,
        nad_name=FLAT_OVERLAY_VMA_VMB_NAD_NAME,
        namespace=namespace,
    ) as nad:
        yield nad


@pytest.fixture(scope="module")
def flat_overlay_vmc_vmd_nad(namespace):
    nad_for_vms = "vmc-vmd"
    with network_nad(
        nad_type=FLAT_OVERLAY_STR,
        network_name=f"{FLAT_L2_BASIC_NETWORK_NAME}-{nad_for_vms}",
        nad_name=f"{FLAT_L2_BASIC_NAD_NAME}-{nad_for_vms}",
        namespace=namespace,
    ) as nad:
        yield nad


@pytest.fixture(scope="module")
def flat_overlay_vme_nad(flat_overlay_second_namespace):
    with network_nad(
        nad_type=FLAT_OVERLAY_STR,
        network_name=FLAT_OVERLAY_VMA_VMB_NETWORK_NAME,
        nad_name=FLAT_OVERLAY_VMA_VMB_NAD_NAME,
        namespace=flat_overlay_second_namespace,
    ) as nad:
        yield nad


@pytest.fixture(scope="module")
def flat_overlay_jumbo_frame_nad(namespace, cluster_hardware_mtu):
    with network_nad(
        nad_type=FLAT_OVERLAY_STR,
        network_name=f"{FLAT_L2_BASIC_NETWORK_NAME}-jumbo",
        nad_name=f"{FLAT_L2_BASIC_NAD_NAME}-jumbo",
        namespace=namespace,
        mtu=cluster_hardware_mtu,
    ) as nad:
        yield nad


@pytest.fixture(scope="module")
def vma_flat_overlay(
    namespace,
    unprivileged_client,
    worker_node1,
    index_number,
    flat_overlay_vma_vmb_nad,
):
    yield from create_flat_overlay_vm(
        vm_name=f"vma-{FLAT_L2_STR}",
        namespace_name=namespace.name,
        nad_name=flat_overlay_vma_vmb_nad.name,
        unprivileged_client=unprivileged_client,
        host_ip_suffix=next(index_number),
        worker_node_hostname=worker_node1.hostname,
    )


@pytest.fixture(scope="module")
def vmb_flat_overlay(
    namespace,
    unprivileged_client,
    worker_node2,
    index_number,
    flat_overlay_vma_vmb_nad,
):
    yield from create_flat_overlay_vm(
        vm_name=f"vmb-{FLAT_L2_STR}",
        namespace_name=namespace.name,
        nad_name=flat_overlay_vma_vmb_nad.name,
        unprivileged_client=unprivileged_client,
        host_ip_suffix=next(index_number),
        worker_node_hostname=worker_node2.hostname,
    )


@pytest.fixture(scope="module")
def vmc_flat_overlay(
    namespace,
    unprivileged_client,
    index_number,
    flat_overlay_vmc_vmd_nad,
):
    yield from create_flat_overlay_vm(
        vm_name=f"vmc-{FLAT_L2_STR}",
        namespace_name=namespace.name,
        nad_name=flat_overlay_vmc_vmd_nad.name,
        unprivileged_client=unprivileged_client,
        host_ip_suffix=next(index_number),
    )


@pytest.fixture(scope="module")
def vmd_flat_overlay(
    namespace,
    unprivileged_client,
    worker_node1,
    index_number,
    flat_overlay_vmc_vmd_nad,
):
    yield from create_flat_overlay_vm(
        vm_name=f"vmd-{FLAT_L2_STR}",
        namespace_name=namespace.name,
        nad_name=flat_overlay_vmc_vmd_nad.name,
        unprivileged_client=unprivileged_client,
        host_ip_suffix=next(index_number),
        worker_node_hostname=worker_node1.hostname,
    )


@pytest.fixture(scope="module")
def vme_flat_overlay(
    flat_overlay_second_namespace,
    unprivileged_client,
    worker_node3,
    index_number,
    flat_overlay_vme_nad,
):
    yield from create_flat_overlay_vm(
        vm_name=f"vme-{FLAT_L2_STR}",
        namespace_name=flat_overlay_second_namespace.name,
        nad_name=flat_overlay_vme_nad.name,
        unprivileged_client=unprivileged_client,
        host_ip_suffix=next(index_number),
        worker_node_hostname=worker_node3.hostname,
    )


@pytest.fixture(scope="module")
def vma_jumbo_flat_l2(
    namespace,
    unprivileged_client,
    worker_node1,
    index_number,
    flat_overlay_jumbo_frame_nad,
):
    yield from create_flat_overlay_vm(
        vm_name=f"vma-jumbo-{FLAT_L2_STR}",
        namespace_name=namespace.name,
        nad_name=flat_overlay_jumbo_frame_nad.name,
        unprivileged_client=unprivileged_client,
        host_ip_suffix=next(index_number),
        worker_node_hostname=worker_node1.hostname,
    )


@pytest.fixture(scope="module")
def vmb_jumbo_flat_l2(
    namespace,
    unprivileged_client,
    worker_node2,
    index_number,
    flat_overlay_jumbo_frame_nad,
):
    yield from create_flat_overlay_vm(
        vm_name=f"vmb-jumbo-{FLAT_L2_STR}",
        namespace_name=namespace.name,
        nad_name=flat_overlay_jumbo_frame_nad.name,
        unprivileged_client=unprivileged_client,
        host_ip_suffix=next(index_number),
        worker_node_hostname=worker_node2.hostname,
    )


@pytest.fixture(scope="module")
def flat_l2_jumbo_frame_packet_size(cluster_network_mtu):
    return (
        cluster_network_mtu - GENEVE_HEADER - UDP_HEADER - IPV4_HEADER - ETHERNET_HEADER
    )


@pytest.fixture()
def flat_overlay_http_server(vmc_flat_overlay):
    vm_console_run_commands(
        console_impl=console.Fedora,
        vm=vmc_flat_overlay,
        commands=[
            f'for i in {{1..{MAX_ITERATIONS_SERVER_CLIENT}}}; do echo -e "{HTTP_SUCCESS_RESPONSE_STR}-${{i}}\n\n" | nc '
            f"-lp {FLAT_L2_PORT}; done &"
        ],
        verify_commands_output=False,
    )


@pytest.fixture()
def flat_overlay_http_client(
    vmd_flat_overlay, vmc_flat_overlay, flat_overlay_vmc_vmd_nad
):
    vmc_ip_address = get_vmi_ip_v4_by_name(
        vm=vmc_flat_overlay, name=flat_overlay_vmc_vmd_nad.name
    )
    # We should compensate for some packet loss during the migration (later step of this test), so we should send
    # more packets than the server will reply to.
    vm_console_run_commands(
        console_impl=console.Fedora,
        vm=vmd_flat_overlay,
        commands=[
            f"for i in {{1..{(MAX_ITERATIONS_SERVER_CLIENT * 2)}}};  do echo -e ' GET http://{vmc_ip_address}"
            f":{FLAT_L2_PORT} HTTP/1.0\n\n' | nc {vmc_ip_address} {FLAT_L2_PORT} -d 1 >> {LOG_FILE_NAME} ; done &"
        ],
        verify_commands_output=False,
    )


@pytest.fixture()
def migrated_vm_server(vmc_flat_overlay):
    migrate_vm_and_verify(vm=vmc_flat_overlay, check_ssh_connectivity=True)


@pytest.fixture()
def packets_received_by_client(vmc_flat_overlay, vmd_flat_overlay):
    # Wait for the server to reply to all the client's requests:
    sample = None
    sampler = TimeoutSampler(
        wait_timeout=TIMEOUT_30SEC,
        sleep=TIMEOUT_5SEC,
        func=vmc_flat_overlay.ssh_exec.run_command,
        command=shlex.split("pgrep -x nc"),
    )
    try:
        for sample in sampler:
            if sample[1]:
                LOGGER.info(f"nc is still running - it's PID number is {sample[1]}")
            if sample[0] == 1:  # No nc process was found
                log_file_output = run_ssh_commands(
                    host=vmd_flat_overlay.ssh_exec,
                    commands=shlex.split(f"cat {LOG_FILE_NAME}"),
                )[0]
                return [
                    line for line in log_file_output.split("\n\n\n") if line.strip()
                ]
    except TimeoutExpiredError:
        LOGGER.error(f"nc process is still running, it's pid is: {sample}")
        raise


@pytest.mark.polarion("CNV-10158")
@pytest.mark.dependency(name="test_flat_overlay_basic_ping")
def test_flat_overlay_basic_ping(
    flat_overlay_vma_vmb_nad, vma_flat_overlay, vmb_flat_overlay
):
    assert_ping_successful(
        src_vm=vma_flat_overlay,
        dst_ip=get_vmi_ip_v4_by_name(
            vm=vmb_flat_overlay, name=flat_overlay_vma_vmb_nad.name
        ),
    )


@pytest.mark.polarion("CNV-10159")
@pytest.mark.dependency(
    name="test_flat_overlay_separate_nads", depends=["test_flat_overlay_basic_ping"]
)
def test_flat_overlay_separate_nads(
    flat_overlay_vma_vmb_nad,
    flat_overlay_vmc_vmd_nad,
    vma_flat_overlay,
    vmb_flat_overlay,
    vmc_flat_overlay,
    vmd_flat_overlay,
):
    # This ping is needed even though it was tested in test_flat_overlay_basic_ping because an additional network
    # (flat_overlay_vmc_vmd_nad) is now created. We want to make sure that the connectivity wasn't harmed by this
    # addition.
    assert_ping_successful(
        src_vm=vma_flat_overlay,
        dst_ip=get_vmi_ip_v4_by_name(
            vm=vmb_flat_overlay, name=flat_overlay_vma_vmb_nad.name
        ),
    )
    assert_ping_successful(
        src_vm=vmc_flat_overlay,
        dst_ip=get_vmi_ip_v4_by_name(
            vm=vmd_flat_overlay, name=flat_overlay_vmc_vmd_nad.name
        ),
    )


@pytest.mark.polarion("CNV-10160")
def test_flat_overlay_separate_nads_no_connectivity(
    flat_overlay_vmc_vmd_nad,
    vma_flat_overlay,
    vmd_flat_overlay,
):
    assert_no_ping(
        src_vm=vma_flat_overlay,
        dst_ip=get_vmi_ip_v4_by_name(
            vm=vmd_flat_overlay,
            name=flat_overlay_vmc_vmd_nad.name,
        ),
    )


@pytest.mark.polarion("CNV-10172")
def test_flat_overlay_connectivity_between_namespaces(
    flat_overlay_vma_vmb_nad,
    flat_overlay_vme_nad,
    vma_flat_overlay,
    vme_flat_overlay,
):
    assert flat_overlay_vma_vmb_nad.name == flat_overlay_vme_nad.name, (
        f"NAD names are not identical:\n first NAD's "
        f"name: {flat_overlay_vma_vmb_nad.name}, second NAD's name: "
        f"{flat_overlay_vme_nad.name}"
    )
    assert_ping_successful(
        src_vm=vma_flat_overlay,
        dst_ip=get_vmi_ip_v4_by_name(
            vm=vme_flat_overlay, name=flat_overlay_vma_vmb_nad.name
        ),
    )


@pytest.mark.polarion("CNV-10173")
def test_flat_overlay_consistent_ip(
    flat_overlay_http_server,
    flat_overlay_http_client,
    migrated_vm_server,
    packets_received_by_client,
):
    # Connect to the server and make sure 20 packets have been received.
    missed_responses_from_the_server = {}
    for index, response in enumerate(packets_received_by_client, start=1):
        if f"{HTTP_SUCCESS_RESPONSE_STR}-{index}" != response:
            missed_responses_from_the_server[f"{HTTP_SUCCESS_RESPONSE_STR}-{index}"] = (
                response
            )
    assert not missed_responses_from_the_server, (
        f"There were less than {MAX_ITERATIONS_SERVER_CLIENT} packets "
        "received from the client. These packets were missed ({expected: received}):\n"
        f"{missed_responses_from_the_server}"
    )


@pytest.mark.polarion("CNV-10162")
def test_flat_l2_jumbo_frame_connectivity(
    skip_when_no_jumbo_frame_support,
    flat_l2_jumbo_frame_packet_size,
    flat_overlay_jumbo_frame_nad,
    vma_jumbo_flat_l2,
    vmb_jumbo_flat_l2,
):
    assert_ping_successful(
        src_vm=vma_jumbo_flat_l2,
        packet_size=flat_l2_jumbo_frame_packet_size,
        dst_ip=get_vmi_ip_v4_by_name(
            vm=vmb_jumbo_flat_l2, name=flat_overlay_jumbo_frame_nad.name
        ),
    )
