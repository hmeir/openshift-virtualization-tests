import logging
import re
import shlex
import time
import urllib
from collections import Counter

import bitmath
import pytest
from ocp_resources.pod import Pod
from ocp_resources.resource import Resource
from ocp_resources.template import Template
from pyhelper_utils.shell import run_command, run_ssh_commands
from timeout_sampler import TimeoutExpiredError, TimeoutSampler

from tests.observability.metrics.constants import (
    CPU_SYSTEM,
    CPU_TIME,
    CPU_USER,
    INSTANCE_TYPE_LABELS,
    KUBEVIRT_VMI_CPU_SYSTEM_USAGE_SECONDS_TOTAL_QUERY_STR,
    KUBEVIRT_VMI_CPU_USAGE_SECONDS_TOTAL_QUERY_STR,
    KUBEVIRT_VMI_CPU_USER_USAGE_SECONDS_TOTAL_QUERY_STR,
    METRIC_SUM_QUERY,
    VIRSH_CPU_ELEMENTS,
)
from utilities.constants import (
    RHEL9_PREFERENCE,
    TIMEOUT_1MIN,
    TIMEOUT_3MIN,
    TIMEOUT_4MIN,
    TIMEOUT_5MIN,
    TIMEOUT_8MIN,
    TIMEOUT_10MIN,
    TIMEOUT_15SEC,
    TIMEOUT_30SEC,
    TIMEOUT_40SEC,
    U1_SMALL,
    VIRT_HANDLER,
)
from utilities.infra import ExecCommandOnPod, get_pod_by_name_prefix
from utilities.network import assert_ping_successful
from utilities.storage import wait_for_dv_expected_restart_count

LOGGER = logging.getLogger(__name__)
TOTAL_10_ITERATIONS = 10
KUBEVIRT_CR_ALERT_NAME = "KubeVirtCRModified"
CURL_QUERY = "curl -k https://localhost:8443/metrics"
PING = "ping"
JOB_NAME = "kubevirt-prometheus-metrics"
TOPK_VMS = 3
SINGLE_VM = 1
ONE_CPU_CORES = 1
ZERO_CPU_CORES = 0
COUNT_TWO = 2
COUNT_THREE = 3
TOTAL_4_ITERATIONS = 4


def get_virsh_cpu_element_usage_dict(vm):
    """
    This function will execute virsh domstats cpu-total command in the virt_launcher_pod
    and return dict of the cpu.user, cpu.system, cpu.time outputs value.

    Args:
        vm (VirtualMachineForTests): VM object.

    Return:
        dict (dict) : dictionary of virsh cpu.user, cpu.system, cpu.time values.
    """
    vcpuinfo = vm.vmi.execute_virsh_command(command="domstats --cpu-total")
    matching_virsh_cpu_elements = [
        line.strip()
        for line in vcpuinfo.split("\n")
        if any(element in line for element in VIRSH_CPU_ELEMENTS)
    ]
    virsh_cpu_elements_dict = {}
    for element in matching_virsh_cpu_elements:
        matching_element_list = element.strip().split("=")
        # convert virsh nanoseconds output to seconds
        virsh_cpu_elements_dict[matching_element_list[0]] = round(
            int(matching_element_list[1]) / 1000000000
        )
    return virsh_cpu_elements_dict


def get_prometheus_cpu_usage_dict(prometheus):
    """
    This function will return a dictionary of kubevirt vmi cpu usage metrics outputs.

    Args:
        prometheus (Prometheus): Prometheus object.

    Returns:
        dict (dict) : dictionary of the kubevirt vmi cpu usage metrics.
    """
    # Sleeping for 30SEC seconds for metric updates
    time.sleep(TIMEOUT_30SEC)
    prometheus_cpu_usage_dict = {
        CPU_USER: get_prometheus_query_output(
            prometheus=prometheus,
            query=KUBEVIRT_VMI_CPU_USER_USAGE_SECONDS_TOTAL_QUERY_STR,
        ),
        CPU_SYSTEM: get_prometheus_query_output(
            prometheus=prometheus,
            query=KUBEVIRT_VMI_CPU_SYSTEM_USAGE_SECONDS_TOTAL_QUERY_STR,
        ),
        CPU_TIME: get_prometheus_query_output(
            prometheus=prometheus, query=KUBEVIRT_VMI_CPU_USAGE_SECONDS_TOTAL_QUERY_STR
        ),
    }
    return prometheus_cpu_usage_dict


def get_prometheus_query_output(prometheus, query):
    """
    This function will perform Prometheus query and return the prometheus query output.

    Args:
        prometheus (Prometheus): Prometheus object.
        query (str): prometheus query string

    Returns:
        int: Prometheus query value output
    """
    return round(float(prometheus.query(query=query)["data"]["result"][0]["value"][1]))


def compare_virsh_and_prometheus_outputs_matching(
    virsh_outputs_list, prometheus_outputs_list
):
    """
    This function compare two lists data matching between virsh list against prometheus list outputs
     by at least 80% of data matching.

    Args:
        virsh_outputs_list (list): list of virsh cpu element outputs
        prometheus_outputs_list (list): list of prometheus cpu element outputs
    """
    mismatch_counter = 0
    expected_mismatch_limit = TOTAL_10_ITERATIONS * 0.2
    for iteration in range(TOTAL_10_ITERATIONS):
        if abs(virsh_outputs_list[iteration] - prometheus_outputs_list[iteration]) > 5:
            mismatch_counter += 1
            if mismatch_counter > expected_mismatch_limit:
                pytest.fail(
                    "Data is not matching between virsh domstats --cpu-total and cpu usage metrics by more than 20%"
                    f"virsh list output: {virsh_outputs_list}, prometheus lists output: {prometheus_outputs_list}"
                )


def get_mutation_component_value_from_prometheus(prometheus, component_name):
    query = (
        'kubevirt_hco_out_of_band_modifications_total{component_name="'
        f'{component_name}"'
        "}"
    )
    metric_results = prometheus.query_sampler(query=query)
    return int(metric_results[0]["value"][1]) if metric_results else 0


def get_changed_mutation_component_value(prometheus, component_name, previous_value):
    samples = TimeoutSampler(
        wait_timeout=TIMEOUT_10MIN,
        sleep=10,
        func=get_mutation_component_value_from_prometheus,
        prometheus=prometheus,
        component_name=component_name,
    )
    try:
        for sample in samples:
            if sample != previous_value:
                return sample
    except TimeoutExpiredError:
        LOGGER.error(
            f"component value did not change for component_name '{component_name}'."
        )
        raise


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
    metric_results = prometheus.query(query="cluster:vmi_request_cpu_cores:sum")[
        "data"
    ]["result"]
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
            if sample and vm_name in [
                name.get("metric").get("name") for name in sample
            ]:
                return sample
    except TimeoutExpiredError:
        LOGGER.error(
            f'vm {vm_name} not found via prometheus query: "{query}" result: {sample}'
        )
        raise


def get_hco_cr_modification_alert_summary_with_count(prometheus, component_name):
    """This function will check the 'KubeVirtCRModified'
    an alert summary generated after the 'kubevirt_hco_out_of_band_modifications_total' metrics triggered.

    Args:
        prometheus (:obj:`Prometheus`): Prometheus object.

    Returns:
        String: Summary of the 'KubeVirtCRModified' alert contains count.

        example:
        Alert summary for single change:
        "1 out-of-band CR modifications were detected in the last 10 minutes."
    """

    # Find an alert "KubeVirtCRModified" and return it's summary.
    def _get_summary():
        alerts = prometheus.get_all_alerts_by_alert_name(
            alert_name=KUBEVIRT_CR_ALERT_NAME
        )
        for alert in alerts:
            if component_name == alert["labels"]["component_name"]:
                return alert.get("annotations", {}).get("summary")

    # Alert is not updated immediately. Wait for 300 seconds.
    samples = TimeoutSampler(
        wait_timeout=TIMEOUT_5MIN,
        sleep=2,
        func=_get_summary,
    )
    try:
        for alert_summary in samples:
            if alert_summary is not None:
                return alert_summary
    except TimeoutError:
        LOGGER.error(f"Summary is not present for Alert {KUBEVIRT_CR_ALERT_NAME}")


def wait_for_summary_count_to_be_expected(
    prometheus, component_name, expected_summary_value
):
    """This function will wait for the expected summary to match with
    the summary message from component specific alert.

    Args:
        prometheus (:obj:`Prometheus`): Prometheus object.
        component_name (String): Name of the component.
        expected_summary_value (Integer): Expected value of the component after update.

    Returns:
        String: It will return the Summary of the component once it matches to the expected_summary.

        example:
        Alert summary for 3 times change in component:
        "3 out-of-band CR modifications were detected in the last 10 minutes."
    """

    def extract_value_from_message(message):
        mo = re.search(
            pattern=r"(?P<count>\d+) out-of-band CR modifications were detected in the last (?P<time>\d+) minutes.",
            string=message,
        )
        if mo:
            match_dict = mo.groupdict()
            return int(match_dict["count"])

    samples = TimeoutSampler(
        wait_timeout=TIMEOUT_10MIN,
        sleep=5,
        func=get_hco_cr_modification_alert_summary_with_count,
        prometheus=prometheus,
        component_name=component_name,
    )
    sample = None
    try:
        for sample in samples:
            if sample:
                value = extract_value_from_message(message=sample)
                if value == expected_summary_value:
                    return
    except TimeoutError:
        LOGGER.error(
            f"Summary count did not update for component {component_name}: "
            f"current={sample} expected={expected_summary_value}"
        )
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
                val[0]: val[-1]
                for val in [
                    label.partition("=")
                    for label in metric_instance_dict["labels"].split(",")
                ]
            }
            metric_results.setdefault(metric_instance_dict["metric"], {}).setdefault(
                "results", []
            ).append(metric_instance_dict)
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
    output = parse_vm_metric_results(
        raw_output=pod.execute(command=["bash", "-c", f"{CURL_QUERY}"])
    )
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
    LOGGER.info(
        f"{VIRT_HANDLER} pod metrics associated with vm: {vm.name} are: {metrics_list}"
    )
    metric_data_mismatch = [
        entity
        for key in expected_values
        for entity in metrics_list
        if not entity.get(key, None) or expected_values[key] not in entity[key]
    ]

    assert not metric_data_mismatch, (
        f"Vm metric validation via {VIRT_HANDLER} pod {vm.vmi.virt_handler_pod}"
        f" failed: {metric_data_mismatch}"
    )


def get_topk_query(metric_names, time_period="5m"):
    """
    Creates a topk query string based on metric_name

    Args:
        metric_names (list): list of strings

        time_period (str): indicates the time period over which top resources would be considered

    Returns:
        str: query string to be used for the topk query
    """
    query_parts = [
        f" sum by (name, namespace) (rate({metric}[{time_period}]))"
        for metric in metric_names
    ]
    return f"topk(3, {(' + ').join(query_parts)})"


def assert_topk_vms(prometheus, query, vm_list, timeout=TIMEOUT_8MIN):
    """
    Performs a topk query against prometheus api, waits until it has expected result entries and returns the
    results

    Args:
        prometheus (Prometheus Object): Prometheus object.
        query (str): Prometheus query string
        vm_list (list): list of vms to show up in topk results
        timeout (int): Timeout value in seconds

    Returns:
        list: List of results

    Raises:
        TimeoutExpiredError: on mismatch between number of vms founds in topk query results vs expected number of vms
    """
    sampler = TimeoutSampler(
        wait_timeout=timeout,
        sleep=5,
        func=prometheus.query_sampler,
        query=urllib.parse.quote_plus(query),
    )
    sample = None
    try:
        for sample in sampler:
            if len(sample) == len(vm_list):
                vms_found = [
                    entry["metric"]["name"]
                    for entry in sample
                    if entry.get("metric", {}).get("name") in vm_list
                ]
                if Counter(vms_found) == Counter(vm_list):
                    return sample
    except TimeoutExpiredError:
        LOGGER.error(
            f'Expected vms: "{vm_list}" for prometheus query:'
            f' "{query}" does not match with actual results: {sample} after {timeout} seconds.'
        )
        raise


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
            assert_ping_successful(
                src_vm=vm, dst_ip="localhost", packet_size=10000, count=20
            )
        else:
            run_ssh_commands(host=vm.ssh_exec, commands=commands)


def run_node_command(vms, command, utility_pods):
    """
    This is a helper function to run a command against a node associated with a given virtual machine, to prepare
    it for metric generation commands.

    Args:
        vms: (List): List of VirtualMachineForTests objects
        utility_pods (list): Utility pods
        command (str): Command to be run against a given node

    Raise:
        Asserts on command execution failure
    """
    # If multiple vms are placed on the same node, we only want to run command against the node once.
    # So we need to collect the node names first
    node_names = []
    for vm in vms:
        node_name = vm.vmi.node.name
        LOGGER.info(f"For vm {vm.name} is placed on node: {node_name}")
        if node_name not in node_names:
            node_names.append(node_name)
    for node_name in node_names:
        LOGGER.info(f'Running command "{command}" on node {node_name}')
        ExecCommandOnPod(utility_pods=utility_pods, node=node_name).exec(
            command=command
        )


def assert_prometheus_metric_values(prometheus, query, vm, timeout=TIMEOUT_5MIN):
    """
    Compares metric query result with expected values

    Args:
        prometheus (Prometheus Object): Prometheus object.
        query (str): Prometheus query string
        vm (VirtualMachineForTests): Vm that is expected to show up in Prometheus query results
        timeout (int): Timeout value in seconds

    Raise:
        Asserts on premetheus results not matching expected result
    """
    results = get_vm_metrics(
        prometheus=prometheus, query=query, vm_name=vm.name, timeout=timeout
    )
    result_entry = [
        result["metric"]
        for result in results
        if result.get("metric") and result["metric"]["name"] == vm.name
    ]

    assert result_entry, (
        f'Prometheus query: "{query}" result: {results} does not include expected vm: '
        f"{vm.name}"
    )

    expected_result = {
        "job": JOB_NAME,
        "service": JOB_NAME,
        "container": VIRT_HANDLER,
        "kubernetes_vmi_label_kubevirt_io_vm": vm.name,
        "kubernetes_vmi_label_kubevirt_io_nodeName": vm.vmi.node.name,
        "namespace": vm.namespace,
        "pod": vm.vmi.virt_handler_pod,
    }
    metric_value_mismatch = [
        {key: result.get(key, "")}
        for result in result_entry
        for key in expected_result
        if not result.get(key, "") or result[key] != expected_result[key]
    ]
    assert metric_value_mismatch, (
        f"For Prometheus query {query} data validation failed for: "
        f"{metric_value_mismatch}"
    )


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

        assert is_swap_enabled(
            vm=vm, swap_name=swap_name
        ), f"Failed to enable swap memory {swap_name} on {vm.name}"
    vm.ssh_exec.executor(sudo=True).run_cmd(cmd=shlex.split("sysctl vm.swappiness=100"))


def get_vmi_phase_count(prometheus, os_name, flavor, workload, query):
    """
    Get the metric from the defined Prometheus query

    Args:
        prometheus (Prometheus object): Prometheus object to interact with the query
        os_name (str): the OS name as it appears on Prometheus, e.g. windows19
        flavor (str): the flavor as it appears on Prometheus, e.g. tiny
        workload (str): the type of the workload on the VM, e.g. server
        query (str): query str to use according to the query_dict

    Returns:
        the metric value
    """
    query = query.format(os_name=os_name, flavor=flavor, workload=workload)
    LOGGER.debug(f"query for prometheus: query={query}")
    response = prometheus.query_sampler(query=query)
    if not response:
        return 0

    return int(response[0]["value"][1])


def wait_until_kubevirt_vmi_phase_count_is_expected(
    prometheus, vmi_annotations, expected, query
):
    os_name = vmi_annotations[Template.VMAnnotations.OS]
    flavor = vmi_annotations[Template.VMAnnotations.FLAVOR]
    workload = vmi_annotations[Template.VMAnnotations.WORKLOAD]
    LOGGER.info(
        f"Waiting for kubevirt_vmi_phase_count: expected={expected} os={os_name} flavor={flavor} workload={workload}"
    )
    query_sampler = TimeoutSampler(
        wait_timeout=TIMEOUT_5MIN,
        sleep=3,
        func=get_vmi_phase_count,
        prometheus=prometheus,
        os_name=os_name,
        flavor=flavor,
        workload=workload,
        query=query,
    )
    sample = None
    try:
        for sample in query_sampler:
            if sample == expected:
                return True
    except TimeoutExpiredError:
        LOGGER.error(
            f"Timeout exception while waiting for a specific value from query: current={sample} expected={expected}"
        )
        raise


def get_prometheus_monitoring_pods(admin_client):
    """
    Get all Prometheus pods within the openshift-monitoring namespace

    Args:
        admin_client (DynamicClient): DynamicClient object

    Returns:
        list: list of all prometheus pods within the openshift-monitoring namespace
    """
    prometheus_pods_monitoring_namespace_list = list(
        Pod.get(
            dyn_client=admin_client,
            namespace="openshift-monitoring",
            label_selector=(
                f"{Resource.ApiGroup.APP_KUBERNETES_IO}/name in "
                "(prometheus-operator, prometheus, prometheus-adapter)"
            ),
        )
    )
    assert (
        prometheus_pods_monitoring_namespace_list
    ), "no matching pods found on the cluster"
    return prometheus_pods_monitoring_namespace_list


def get_not_running_prometheus_pods(admin_client):
    """
    Get all Prometheus pods that are not in Running status

    Args:
        admin_client (DynamicClient): DynamicClient object

    Returns:
        dict: dict of prometheus pods' name (key) and status (value) that are not in Running status
    """
    prometheus_pods_monitoring_namespace_list = get_prometheus_monitoring_pods(
        admin_client=admin_client
    )
    return {
        pod.name: pod.status
        for pod in prometheus_pods_monitoring_namespace_list
        if pod.status != Pod.Status.RUNNING
    }


def get_vm_cpu_info_from_prometheus(prometheus, vm_name):
    query = urllib.parse.quote_plus(
        "kubevirt_vmi_node_cpu_affinity{"
        f'kubernetes_vmi_label_kubevirt_io_domain="{vm_name}"'
        "}"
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
        LOGGER.error(
            f"Failed to get data from query '{query}' in time. Current data: {sample}"
        )
        raise


def validate_vmi_node_cpu_affinity_with_prometheus(prometheus, nodes, vm):
    vm_cpu = vm.instance.spec.template.spec.domain.cpu
    cpu_count_from_vm = (
        (vm_cpu.threads or 1) * (vm_cpu.cores or 1) * (vm_cpu.sockets or 1)
    )
    LOGGER.info(f"Cpu count from vm {vm.name}: {cpu_count_from_vm}")
    cpu_info_from_prometheus = get_vm_cpu_info_from_prometheus(
        prometheus=prometheus, vm_name=vm.name
    )
    LOGGER.info(f"CPU information from prometheus: {cpu_info_from_prometheus}")
    cpu_count_from_vm_node = int(vm.vmi.node.instance.status.capacity.cpu)
    LOGGER.info(f"Cpu count from node {vm.vmi.node.name}: {cpu_count_from_vm_node}")

    if cpu_count_from_vm > 1:
        cpu_count_from_vm_node = cpu_count_from_vm_node * cpu_count_from_vm

    assert cpu_count_from_vm_node == cpu_info_from_prometheus, (
        f"Actual CPU count {cpu_count_from_vm_node} not matching with "
        f"expected CPU count {len(cpu_info_from_prometheus)} for VM CPU {cpu_count_from_vm}"
    )


def get_vmi_memory_domain_metric_value_from_prometheus(prometheus, vmi_name, query):
    metric_query_output = prometheus.query(query=query)["data"]["result"]
    LOGGER.info(f"Query {query} Output: {metric_query_output}")
    value = [
        int(query_ouput["value"][1])
        for query_ouput in metric_query_output
        if query_ouput["metric"].get("name") == vmi_name
    ]
    assert value, f"Metrics: '{query}' did not return any value, Current Metrics data: {metric_query_output}"
    return value[0]


def wait_for_metrics_match(prometheus, vm, expected_value):
    metric_value = get_vmi_memory_domain_metric_value_from_prometheus(
        prometheus=prometheus,
        vmi_name=vm.vmi.name,
        query="kubevirt_vmi_memory_used_bytes",
    )
    LOGGER.info(
        f"Matching current metric value '{metric_value}' with expected value '{expected_value}'"
    )
    return expected_value == metric_value


def get_vmi_dommemstat_from_vm(vmi_dommemstat, domain_memory_string):
    # Find string from list in the dommemstat and convert to bytes from KiB.
    vmi_domain_memory_match = re.match(
        rf".*(?:^|\n|){domain_memory_string} (\d+).*", vmi_dommemstat, re.DOTALL
    )

    assert vmi_domain_memory_match, (
        f"No match '{domain_memory_string}' found for VM's domain memory in "
        f"VMI's dommemstat {vmi_dommemstat}"
    )
    matched_vmi_domain_memory_bytes = bitmath.KiB(
        int(vmi_domain_memory_match.group(1))
    ).to_Byte()
    return matched_vmi_domain_memory_bytes


def get_used_memory_vmi_dommemstat(vm):
    vmi_dommemstat = vm.vmi.get_dommemstat()
    available_memory = get_vmi_dommemstat_from_vm(
        vmi_dommemstat=vmi_dommemstat, domain_memory_string="available"
    )
    usable_memory = get_vmi_dommemstat_from_vm(
        vmi_dommemstat=vmi_dommemstat, domain_memory_string="usable"
    )

    LOGGER.info(f"Available Memory: {available_memory}. Usable Memory: {usable_memory}")
    return int(available_memory - usable_memory)


def pause_unpause_dommemstat(vm, period=0):
    vm.vmi.execute_virsh_command(command=f"dommemstat --period {period}")


def assert_vmi_dommemstat_with_metric_value(prometheus, vm):
    vmi_used_memory_dommemstat = get_used_memory_vmi_dommemstat(vm=vm)
    samples = TimeoutSampler(
        wait_timeout=TIMEOUT_5MIN,
        sleep=15,
        func=wait_for_metrics_match,
        prometheus=prometheus,
        vm=vm,
        expected_value=vmi_used_memory_dommemstat,
    )

    for sample in samples:
        if sample:
            return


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


def wait_for_prometheus_query_result_matches_expected_value(
    prometheus, query, expected_value
):
    """
    This function waiting of Prometheus query output to match expected value
    Args:
        prometheus (Prometheus): Prometheus object
        query (str): Prometheus query string
        expected_value (str): expected_value

    Returns:
        dict: Dictionary of prometheus query output.
    """
    sampler = TimeoutSampler(
        wait_timeout=TIMEOUT_5MIN,
        sleep=TIMEOUT_30SEC,
        func=prometheus.query_sampler,
        query=query,
    )
    sample = None
    try:
        for sample in sampler:
            if (
                sample
                and sample[0].get("value")
                and sample[0]["value"][1] == expected_value
            ):
                return sample[0]
    except TimeoutExpiredError:
        LOGGER.error(
            f"timeout exception waiting Prometheus query to match expected value: {expected_value}"
            f"query: {query}, results: {sample}"
        )
        raise


def wait_for_prometheus_query_result_node_value_update(prometheus, query, node):
    """
    This function is waiting for Prometheus query node label value to be update.
    Args:
        prometheus (Prometheus): Prometheus object
        query (str): Prometheus query string
        node (str): previous vmi node name
    """
    sampler = TimeoutSampler(
        wait_timeout=TIMEOUT_5MIN,
        sleep=TIMEOUT_30SEC,
        func=prometheus.query_sampler,
        query=query,
    )
    sample = None
    try:
        for sample in sampler:
            if (
                sample
                and sample[0].get("metric")
                and sample[0].get("metric").get("node")
                and sample[0]["metric"]["node"] != node
            ):
                return

    except TimeoutExpiredError:
        LOGGER.error(
            f"timeout exception waiting  query: {query} Node: {node} to change, results: {sample}"
        )
        raise


def assert_instancetype_labels(prometheus_output, expected_labels):
    """
    This function will assert prometheus query output labels against expected labels.

    Args:
        prometheus_output (dict): Prometheus query output.
        expected_labels (dict): expected instancetype labels
    """
    data_mismatch = []
    for label in INSTANCE_TYPE_LABELS:
        if prometheus_output["metric"][label] != expected_labels[label]:
            data_mismatch.append(prometheus_output["metric"][label])
    assert not data_mismatch, (
        f"Data mismatch: {data_mismatch}!"
        f"expected labels: {expected_labels}, actual labels: {prometheus_output}"
    )


def wait_for_metric_reset(prometheus, metric_name, timeout=TIMEOUT_4MIN):
    samples = TimeoutSampler(
        wait_timeout=timeout,
        sleep=TIMEOUT_15SEC,
        func=lambda: prometheus.query_sampler(query=metric_name),
    )
    sample = None
    try:
        for sample in samples:
            if not sample:
                return
            else:
                LOGGER.info(
                    f"metric: {metric_name} value is: {sample}, waiting for metric to reset"
                )
    except TimeoutExpiredError:
        LOGGER.info(f"Operator metrics value: {sample}, expected is None")
        raise


def restart_cdi_worker_pod(unprivileged_client, dv, pod_prefix):
    initial_dv_restartcount = dv.instance.get("status", {}).get("restartCount", 0)
    for iteration in range(TOTAL_4_ITERATIONS - initial_dv_restartcount):
        pod = get_pod_by_name_prefix(
            dyn_client=unprivileged_client,
            pod_prefix=pod_prefix,
            namespace=dv.namespace,
        )
        dv_restartcount = dv.instance.get("status", {}).get("restartCount", 0)
        run_command(
            command=shlex.split(f"oc exec -n {dv.namespace} {pod.name} -- kill 1"),
            check=False,
        )
        wait_for_dv_expected_restart_count(dv=dv, expected_result=dv_restartcount + 1)


def fail_if_not_zero_restartcount(dv):
    restartcount = dv.instance.get("status", {}).get("restartCount", 0)

    if restartcount != 0:
        pytest.fail(
            f"dv {dv.name} restartcount is not zero,\n actual restartcount: {restartcount}"
        )


def wait_for_no_metrics_value(prometheus, metric_name):
    samples = TimeoutSampler(
        wait_timeout=TIMEOUT_3MIN,
        sleep=TIMEOUT_40SEC,
        func=prometheus.query,
        query=METRIC_SUM_QUERY.format(
            metric_name=metric_name,
            instance_type_name=U1_SMALL,
            preference=RHEL9_PREFERENCE,
        ),
    )
    counter = 0
    sample = None
    try:
        for sample in samples:
            if not sample.get("data").get("result"):
                counter += 1
                if counter >= 3:
                    return
            else:
                counter = 0
    except TimeoutExpiredError:
        LOGGER.error(f"There is another vms on the cluster: {sample}")
        raise
