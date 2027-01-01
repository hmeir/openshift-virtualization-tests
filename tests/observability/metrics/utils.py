import logging
import math
import re
import shlex
import time
import urllib

from ocp_resources.virtual_machine import VirtualMachine
from ocp_utilities.monitoring import Prometheus
from pyhelper_utils.shell import run_ssh_commands
from timeout_sampler import TimeoutExpiredError, TimeoutSampler

from tests.observability.metrics.constants import (
    GO_VERSION_STR,
    KUBE_VERSION_STR,
)
from utilities.constants import (
    TIMEOUT_1MIN,
    TIMEOUT_4MIN,
    TIMEOUT_5MIN,
    TIMEOUT_10SEC,
    TIMEOUT_15SEC,
    TIMEOUT_30SEC,
    VIRT_HANDLER,
)
from utilities.network import assert_ping_successful
from utilities.virt import VirtualMachineForTests

LOGGER = logging.getLogger(__name__)
CURL_QUERY = "curl -k https://localhost:8443/metrics"
PING = "ping"
TOPK_VMS = 3
SINGLE_VM = 1
ONE_CPU_CORES = 1
ZERO_CPU_CORES = 0
COUNT_TWO = 2
COUNT_THREE = 3
TOTAL_4_ITERATIONS = 4


def wait_for_metric_vmi_request_cpu_cores_output(prometheus, expected_cpu):
    """
    This function will wait for the expected metrics core cpu to show up in Prometheus query output
    and return if results equal to the expected total requested cpu for all total vm's
    Args:
        prometheus (Prometheus): Prometheus object
        expected_cpu (int):  expected core cpu
    Raise:
        TimeoutExpiredError: if the expected results does not show up in prometheus query output
    """
    sampler = TimeoutSampler(
        wait_timeout=TIMEOUT_5MIN,
        sleep=TIMEOUT_30SEC,
        func=get_prometheus_vmi_request_cpu_sum_query_value,
        prometheus=prometheus,
    )
    sample = None
    try:
        for sample in sampler:
            if round(sample * 10) == expected_cpu:
                return
    except TimeoutExpiredError:
        LOGGER.error(
            f"timeout exception waiting for prometheus output, expected results: {expected_cpu}\n"
            f"actual results: {sample}"
        )
        raise


def get_prometheus_vmi_request_cpu_sum_query_value(prometheus):
    """
    This function will perform Prometheus query cluster:vmi_request_cpu_cores:sum and return query cpu output result

    Args:
        prometheus (Prometheus): Prometheus object.

    Returns:
        float: prometheus query value output, return 0.0 if case no results found

    """
    metric_results = prometheus.query(query="cluster:vmi_request_cpu_cores:sum")["data"]["result"]
    return float(metric_results[0]["value"][1]) if metric_results else 0.0


def get_vm_metrics(prometheus, query, vm_name, timeout=TIMEOUT_5MIN):
    """
    Performs Prometheus query, waits for the expected vm related metrics to show up in results,
    returns the query results

    Args:
        prometheus(Prometheus Object): Prometheus object.
        query(str): Prometheus query string (for strings with special characters they need to be parsed by the
        caller)
        vm_name(str): name of the vm to look for in prometheus query results
        timeout(int): Timeout value in seconds

    Returns:
        list: List of query results if appropriate vm name is found in the results.

    Raise:
        TimeoutExpiredError: if a given vm name does not show up in prometheus query results

    """
    sampler = TimeoutSampler(
        wait_timeout=timeout,
        sleep=5,
        func=prometheus.query_sampler,
        query=query,
    )
    sample = None
    try:
        for sample in sampler:
            if sample and vm_name in [name.get("metric").get("name") for name in sample]:
                return sample
    except TimeoutExpiredError:
        LOGGER.error(f'vm {vm_name} not found via prometheus query: "{query}" result: {sample}')
        raise


def parse_vm_metric_results(raw_output):
    """
    Parse metrics received from virt-handler pod

    Args:
        raw_output (str): raw metric output received from virt-handler pods

    Returns:
        dict: Dictionary of parsed output
    """
    regex_metrics = r"(?P<metric>\S+)\{(?P<labels>[^\}]+)\}[ ](?P<value>\d+)"
    metric_results = {}
    for line in raw_output.splitlines():
        if line.startswith("# HELP"):
            metric, description = line[7:].split(" ", 1)
            metric_results.setdefault(metric, {})["help"] = description
        elif line.startswith("# TYPE"):
            metric, metric_type = line[7:].split(" ", 1)
            metric_results.setdefault(metric, {})["type"] = metric_type
        elif re.match(regex_metrics, line):
            metric_instance_dict = re.match(regex_metrics, line).groupdict()
            metric_instance_dict["labeldict"] = {
                val[0]: val[-1] for val in [label.partition("=") for label in metric_instance_dict["labels"].split(",")]
            }
            metric_results.setdefault(metric_instance_dict["metric"], {}).setdefault("results", []).append(
                metric_instance_dict
            )
        else:
            metric, metric_type = line.split(" ", 1)
            metric_results.setdefault(metric, {})["type"] = metric_type
    return metric_results


def assert_vm_metric_virt_handler_pod(query, vm):
    """
    Get vm metric information from virt-handler pod

    Args:
        query (str): Prometheus query string
        vm (VirtualMachineForTests): A VirtualMachineForTests

    """
    pod = vm.vmi.virt_handler_pod
    output = parse_vm_metric_results(raw_output=pod.execute(command=["bash", "-c", f"{CURL_QUERY}"]))
    assert output, f'No query output found from {VIRT_HANDLER} pod "{pod.name}" for query: "{CURL_QUERY}"'
    metrics_list = []
    if query in output:
        metrics_list = [
            result["labeldict"]
            for result in output[query]["results"]
            if "labeldict" in result and vm.name in result["labeldict"]["name"]
        ]
    assert metrics_list, (
        f'{VIRT_HANDLER} pod query:"{CURL_QUERY}" did not return any vm metric information for vm: {vm.name} '
        f"from {VIRT_HANDLER} pod: {pod.name}. "
    )
    assert_validate_vm_metric(vm=vm, metrics_list=metrics_list)


def assert_validate_vm_metric(vm, metrics_list):
    """
    Validate vm metric information fetched from virt-handler pod

    Args:
        vm (VirtualMachineForTests): A VirtualMachineForTests
        metrics_list (list): List of metrics entries collected from associated Virt-handler pod

    """
    expected_values = {
        "kubernetes_vmi_label_kubevirt_io_nodeName": vm.vmi.node.name,
        "namespace": vm.namespace,
        "node": vm.vmi.node.name,
    }
    LOGGER.info(f"{VIRT_HANDLER} pod metrics associated with vm: {vm.name} are: {metrics_list}")
    metric_data_mismatch = [
        entity
        for key in expected_values
        for entity in metrics_list
        if not entity.get(key, None) or expected_values[key] not in entity[key]
    ]

    assert not metric_data_mismatch, (
        f"Vm metric validation via {VIRT_HANDLER} pod {vm.vmi.virt_handler_pod}" f" failed: {metric_data_mismatch}"
    )


def run_vm_commands(vms, commands):
    """
    This helper function, runs commands on vms to generate metrics.
    Args:
        vms (list): List of VirtualMachineForTests
        commands (list): Used to execute commands against nodes (where created vms are scheduled)

    """
    commands = [shlex.split(command) for command in commands]
    LOGGER.info(f"Commands: {commands}")
    for vm in vms:
        if any(command[0].startswith("ping") for command in commands):
            assert_ping_successful(src_vm=vm, dst_ip="localhost", packet_size=10000, count=20)
        else:
            run_ssh_commands(host=vm.ssh_exec, commands=commands)


def is_swap_enabled(vm, swap_name=r"\/dev\/zram0"):
    out = run_ssh_commands(host=vm.ssh_exec, commands=shlex.split("swapon --raw"))
    LOGGER.info(f"Swap: {out}")
    if not out:
        return False
    return bool(re.findall(f"{swap_name}", "".join(out)))


def enable_swap_fedora_vm(vm):
    """
    Enable swap on on fedora vms

    Args:
       vm (VirtualMachineForTests): a VirtualMachineForTests, on which swap is to be enabled

    Raise:
        Asserts if swap memory is not enabled on a given vm
    """
    if not is_swap_enabled(vm=vm):
        swap_name = "myswap"
        for command in [
            f"dd if=/dev/zero of=/{swap_name} bs=1M count=1000",
            f"chmod 600 /{swap_name}",
            f"mkswap /{swap_name}",
            f"swapon /{swap_name}",
        ]:
            vm.ssh_exec.executor(sudo=True).run_cmd(cmd=shlex.split(command))

        assert is_swap_enabled(vm=vm, swap_name=swap_name), f"Failed to enable swap memory {swap_name} on {vm.name}"
    vm.ssh_exec.executor(sudo=True).run_cmd(cmd=shlex.split("sysctl vm.swappiness=100"))


def get_vm_cpu_info_from_prometheus(prometheus, vm_name):
    query = urllib.parse.quote_plus(
        "kubevirt_vmi_node_cpu_affinity{" f'kubernetes_vmi_label_kubevirt_io_domain="{vm_name}"' "}"
    )
    samples = TimeoutSampler(
        wait_timeout=TIMEOUT_1MIN,
        sleep=2,
        func=prometheus.query_sampler,
        query=query,
    )
    sample = None
    try:
        for sample in samples:
            if sample:
                return int(sample[0]["value"][1])
    except TimeoutExpiredError:
        LOGGER.error(f"Failed to get data from query '{query}' in time. Current data: {sample}")
        raise


def validate_vmi_node_cpu_affinity_with_prometheus(prometheus, nodes, vm):
    vm_cpu = vm.instance.spec.template.spec.domain.cpu
    cpu_count_from_vm = (vm_cpu.threads or 1) * (vm_cpu.cores or 1) * (vm_cpu.sockets or 1)
    LOGGER.info(f"Cpu count from vm {vm.name}: {cpu_count_from_vm}")
    cpu_info_from_prometheus = get_vm_cpu_info_from_prometheus(prometheus=prometheus, vm_name=vm.name)
    LOGGER.info(f"CPU information from prometheus: {cpu_info_from_prometheus}")
    cpu_count_from_vm_node = int(vm.vmi.node.instance.status.capacity.cpu)
    LOGGER.info(f"Cpu count from node {vm.vmi.node.name}: {cpu_count_from_vm_node}")

    if cpu_count_from_vm > 1:
        cpu_count_from_vm_node = cpu_count_from_vm_node * cpu_count_from_vm

    assert cpu_count_from_vm_node == cpu_info_from_prometheus, (
        f"Actual CPU count {cpu_count_from_vm_node} not matching with "
        f"expected CPU count {len(cpu_info_from_prometheus)} for VM CPU {cpu_count_from_vm}"
    )


def get_resource_object(admin_client, related_objects, resource_kind, resource_name):
    for related_obj in related_objects:
        if resource_kind.__name__ == related_obj["kind"]:
            namespace = related_obj.get("namespace")
            if namespace:
                return resource_kind(
                    client=admin_client,
                    name=resource_name,
                    namespace=namespace,
                )
            return resource_kind(
                client=admin_client,
                name=resource_name,
            )


def assert_virtctl_version_equal_metric_output(virtctl_server_version, metric_output):
    mismatch_result = []
    for virt_handler_pod_metrics in metric_output:
        metric_result = virt_handler_pod_metrics.get("metric")
        if (
            metric_result[KUBE_VERSION_STR] != virtctl_server_version[KUBE_VERSION_STR]
            or metric_result[GO_VERSION_STR] != virtctl_server_version[GO_VERSION_STR]
        ):
            mismatch_result.append(metric_result)
    assert not mismatch_result, (
        f"Data mismatch, expected version results:{virtctl_server_version}\n" f"actual results {metric_result}"
    )


def network_packets_received(vm: VirtualMachineForTests, interface_name: str) -> dict[str, str]:
    ip_link_show_content = run_ssh_commands(host=vm.ssh_exec, commands=shlex.split("ip -s link show"))[0]
    pattern = re.compile(
        rf".*?{re.escape(interface_name)}:.*?"  # Match the line with the interface name
        r"(?:RX:\s+bytes\s+packets\s+errors\s+dropped\s+.*?(\d+)\s+(\d+)\s+(\d+)\s+(\d+)).*?"  # Capture RX stats
        r"(?:TX:\s+bytes\s+packets\s+errors\s+dropped\s+.*?(\d+)\s+(\d+)\s+(\d+)\s+(\d+))",  # Capture TX stats
        re.DOTALL | re.IGNORECASE,
    )
    match = pattern.search(string=ip_link_show_content)
    if match:
        rx_bytes, rx_packets, rx_errs, rx_drop, tx_bytes, tx_packets, tx_errs, tx_drop = match.groups()
        return {
            "rx_bytes": rx_bytes,
            "rx_packets": rx_packets,
            "rx_errs": rx_errs,
            "rx_drop": rx_drop,
            "tx_bytes": tx_bytes,
            "tx_packets": tx_packets,
            "tx_errs": tx_errs,
            "tx_drop": tx_drop,
        }
    return {}


def compare_network_traffic_bytes_and_metrics(
    prometheus: Prometheus, vm: VirtualMachineForTests, vm_interface_name: str
) -> bool:
    packet_received = network_packets_received(vm=vm, interface_name=vm_interface_name)
    rx_tx_indicator = False
    LOGGER.info("Waiting for metric kubevirt_vmi_network_traffic_bytes_total to update")
    time.sleep(TIMEOUT_15SEC)
    metric_result = (
        prometheus.query(query=f"kubevirt_vmi_network_traffic_bytes_total{{name='{vm.name}'}}")
        .get("data")
        .get("result")
    )
    for entry in metric_result:
        entry_value = entry.get("value")[1]
        if math.isclose(
            int(entry_value), int(packet_received[f"{entry.get('metric').get('type')}_bytes"]), rel_tol=0.05
        ):
            rx_tx_indicator = True
        else:
            return False
    if rx_tx_indicator:
        return True


def validate_network_traffic_metrics_value(prometheus: Prometheus, vm: VirtualMachine, interface_name: str) -> None:
    samples = TimeoutSampler(
        wait_timeout=TIMEOUT_4MIN,
        sleep=TIMEOUT_10SEC,
        func=compare_network_traffic_bytes_and_metrics,
        prometheus=prometheus,
        vm=vm,
        vm_interface_name=interface_name,
    )
    try:
        for sample in samples:
            if sample:
                return
    except TimeoutExpiredError:
        LOGGER.error("Metric value and domistat value not correlate.")
        raise
