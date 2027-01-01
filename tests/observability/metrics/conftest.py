import logging

import pytest
from ocp_resources.datavolume import DataVolume
from ocp_resources.deployment import Deployment
from ocp_resources.pod import Pod
from ocp_resources.resource import ResourceEditor
from ocp_resources.virtual_machine import VirtualMachine
from ocp_utilities.infra import cluster_resource
from pytest_testconfig import py_config
from timeout_sampler import TimeoutExpiredError, TimeoutSampler

from tests.observability.metrics.constants import (
    CNV_VMI_STATUS_RUNNING_COUNT,
    KUBEVIRT_VMI_MEMORY_DOMAIN_BYTE,
    KUBEVIRT_VMI_PHASE_COUNT_STR,
)
from tests.observability.metrics.utils import (
    KUBEVIRT_CR_ALERT_NAME,
    SINGLE_VM,
    ZERO_CPU_CORES,
    enable_swap_fedora_vm,
    fail_if_not_zero_restartcount,
    get_mutation_component_value_from_prometheus,
    get_not_running_prometheus_pods,
    get_resource_object,
    get_vmi_dommemstat_from_vm,
    get_vmi_memory_domain_metric_value_from_prometheus,
    get_vmi_phase_count,
    pause_unpause_dommemstat,
    restart_cdi_worker_pod,
    run_node_command,
    run_vm_commands,
    wait_for_metric_reset,
    wait_for_metric_vmi_request_cpu_cores_output,
    wait_for_no_metrics_value,
)
from tests.utils import create_vms, wait_for_cr_labels_change
from utilities.constants import (
    CDI_UPLOAD_TMP_PVC,
    CLUSTER_NETWORK_ADDONS_OPERATOR,
    PVC,
    SOURCE_POD,
    TIMEOUT_2MIN,
    TIMEOUT_10MIN,
    TIMEOUT_30MIN,
    VERSION_LABEL_KEY,
    WARNING_STR,
    Images,
)
from utilities.hco import wait_for_hco_conditions
from utilities.infra import (
    create_ns,
    get_http_image_url,
    scale_deployment_replicas,
    unique_name,
)
from utilities.storage import create_dv, wait_for_cdi_worker_pod
from utilities.virt import (
    VirtualMachineForTests,
    fedora_vm_body,
    running_vm,
    target_vm_from_cloning_job,
)

UPLOAD_STR = "upload"
CDI_UPLOAD_PRIME = "cdi-upload-prime"

LOGGER = logging.getLogger(__name__)


def wait_for_component_value_to_be_expected(prometheus, component_name, expected_count):
    """This function will wait till the expected value is greater than or equal to
    the value from Prometheus for the specific component_name.

    Args:
        prometheus (:obj:`Prometheus`): Prometheus object.
        component_name (String): Name of the component.
        expected_count (int): Expected value of the component after update.

    Returns:
        int: It will return the value of the component once it matches to the expected_count.
    """
    samples = TimeoutSampler(
        wait_timeout=TIMEOUT_10MIN,
        sleep=50,
        func=get_mutation_component_value_from_prometheus,
        prometheus=prometheus,
        component_name=component_name,
    )
    sample = None
    try:
        for sample in samples:
            if sample >= expected_count:
                return sample
    except TimeoutExpiredError:
        LOGGER.error(
            f"{component_name} value did not update. Current value {sample} and expected value {expected_count}"
        )
        raise


@pytest.fixture()
def updated_resource_with_invalid_label(
    request, admin_client, hco_namespace, hco_status_related_objects
):
    resource_name = request.param["name"]
    resource = get_resource_object(
        related_objects=hco_status_related_objects,
        admin_client=admin_client,
        resource_kind=request.param["resource"],
        resource_name=request.param["name"],
    )
    labels = resource.instance.metadata.labels
    LOGGER.info(f"Updating metadata.label.{VERSION_LABEL_KEY} for {resource_name} ")
    with ResourceEditor(
        patches={
            resource: {
                "metadata": {
                    "labels": {VERSION_LABEL_KEY: None},
                    "namespace": hco_namespace.name,
                },
            }
        }
    ):
        wait_for_cr_labels_change(component=resource, expected_value=labels)
        yield


@pytest.fixture(scope="module")
def alert_dictionary_kubevirt_cr_modified():
    return {
        "alert_name": KUBEVIRT_CR_ALERT_NAME,
        "labels": {
            "severity": WARNING_STR,
            "operator_health_impact": WARNING_STR,
        },
    }


@pytest.fixture()
def updated_resource_multiple_times_with_invalid_label(
    request, prometheus, admin_client, hco_namespace, hco_status_related_objects
):
    """
    This fixture will repeatedly modify the given resource with invalid metadata labels.

    Args:
        admin_client (DynamicClient): OCP client with Admin permissions
        hco_namespace (Namespace): HCO namespace

    Returns:
        int: Returns latest metrics value of a given component once it matches to the expected_count
    """
    count = request.param["count"]
    comp_name = request.param["comp_name"]
    resource_name = request.param["name"]
    resource_version = None
    resource = get_resource_object(
        related_objects=hco_status_related_objects,
        admin_client=admin_client,
        resource_kind=request.param["resource"],
        resource_name=resource_name,
    )
    assert resource.exists, f"Resource: {comp_name} does not exist"
    labels = resource.instance.metadata.labels
    # Create the ResourceEditor once and then re-use it to make sure we are modifying
    # the resource exactly X times. Since the resource would be reconciled by HCO, there is no need to restore.
    increasing_value = get_mutation_component_value_from_prometheus(
        prometheus=prometheus, component_name=comp_name
    )
    LOGGER.warning(
        f"For {resource.name} starting value:{increasing_value}, resource version: {resource_version}"
    )
    updated_value = 0
    for index in range(count):
        increasing_value += 1
        resource_editor = ResourceEditor(
            patches={
                resource: {
                    "metadata": {
                        "labels": {VERSION_LABEL_KEY: None},
                    },
                }
            }
        )
        resource_editor.update()
        wait_for_cr_labels_change(component=resource, expected_value=labels)
        updated_value = wait_for_component_value_to_be_expected(
            prometheus=prometheus,
            component_name=comp_name,
            expected_count=increasing_value,
        )
    yield updated_value
    wait_for_hco_conditions(admin_client=admin_client, hco_namespace=hco_namespace)


@pytest.fixture()
def mutation_count_before_change(request, prometheus):
    component_name = request.param
    LOGGER.info(f"Getting component '{component_name}' mutation count before change.")
    return get_mutation_component_value_from_prometheus(
        prometheus=prometheus,
        component_name=component_name,
    )


@pytest.fixture(scope="module")
def unique_namespace(unprivileged_client):
    """
    Creates a namespace to be used by key metrics test cases.

    Yields:
        Namespace object to be used by the tests
    """
    namespace_name = unique_name(name="key-metrics")
    yield from create_ns(unprivileged_client=unprivileged_client, name=namespace_name)


@pytest.fixture()
def stopped_metrics_vm(running_metric_vm):
    running_metric_vm.stop(wait=True)
    yield


@pytest.fixture()
def starting_metrics_vm(running_metric_vm):
    running_metric_vm.start(wait=True)
    yield


@pytest.fixture()
def paused_metrics_vm(running_metric_vm):
    running_metric_vm.vmi.pause(wait=True)
    yield


@pytest.fixture(scope="module")
def initial_metric_cpu_value_zero(prometheus):
    wait_for_metric_vmi_request_cpu_cores_output(
        prometheus=prometheus, expected_cpu=ZERO_CPU_CORES
    )


@pytest.fixture(scope="class")
def error_state_vm(unique_namespace, unprivileged_client):
    vm_name = "vm-in-error-state"
    with cluster_resource(VirtualMachineForTests)(
        name=vm_name,
        namespace=unique_namespace.name,
        body=fedora_vm_body(name=vm_name),
        client=unprivileged_client,
        node_selector="non-existent-node",
    ) as vm:
        vm.start()
        vm.wait_for_specific_status(status=VirtualMachine.Status.ERROR_UNSCHEDULABLE)
        yield


@pytest.fixture(scope="module")
def vm_list(unique_namespace):
    """
    Creates n vms, waits for them all to go to running state and cleans them up at the end

    Args:
        unique_namespace (Namespace): Creates namespaces to be used by the test

    Yields:
        list: list of VirtualMachineForTests created
    """
    vms_list = create_vms(
        name_prefix="key-metric-vm", namespace_name=unique_namespace.name
    )
    for vm in vms_list:
        running_vm(vm=vm)
        enable_swap_fedora_vm(vm=vm)
    yield vms_list
    for vm in vms_list:
        vm.clean_up()


@pytest.fixture()
def node_setup(request, vm_list, workers_utility_pods):
    """
    This fixture runs commands on nodes hosting vms and reverses the changes at the end.

    Args:
        vm_list (list): Gets the list of vms created as a part of suite level set up.
        workers_utility_pods (list): Utility pods from worker nodes.

    """
    node_command = request.param.get("node_command")

    if node_command:
        vms = vm_list[: request.param.get("num_vms", SINGLE_VM)]
        run_node_command(
            vms=vms,
            utility_pods=workers_utility_pods,
            command=node_command["setup"],
        )

        yield
        run_node_command(
            vms=vms,
            utility_pods=workers_utility_pods,
            command=node_command["cleanup"],
        )
    else:
        yield


@pytest.fixture()
def vm_metrics_setup(request, vm_list):
    """
    This fixture runs commands against the vms to generate metrics

    Args:
        vm_list (list): Gets the list of vms created as a part of suite level set up

    Yields:
        list: list of vm objects against which commands to generate metric has been issued
    """
    vm_commands = request.param.get("vm_commands")
    vms = vm_list[: request.param.get("num_vms", SINGLE_VM)]
    if vm_commands:
        run_vm_commands(vms=vms, commands=vm_commands)

    yield vms


@pytest.fixture(scope="class")
def vmi_phase_count_before(request, prometheus):
    """
    This fixture queries Prometheus with the query in the get_vmi_phase_count before a VM is created
    and keeps the value for verification
    """
    return get_vmi_phase_count(
        prometheus=prometheus,
        os_name=request.param["labels"]["os"],
        flavor=request.param["labels"]["flavor"],
        workload=request.param["labels"]["workload"],
        query=request.param["query"],
    )


@pytest.fixture(scope="module", autouse=True)
def metrics_sanity(admin_client):
    """
    Perform verification in order to ensure that the cluster is ready for metrics-related tests
    """
    LOGGER.info("Verify that Prometheus pods exist and running as expected")
    samples = TimeoutSampler(
        wait_timeout=TIMEOUT_2MIN,
        sleep=1,
        func=get_not_running_prometheus_pods,
        admin_client=admin_client,
    )
    sample = None
    try:
        for sample in samples:
            if not sample:
                break
    except TimeoutExpiredError:
        LOGGER.error(
            f"timeout awaiting all Prometheus pods to be in Running status: violating_pods={sample}"
        )
        raise


@pytest.fixture(scope="class")
def stopped_vm(vm_from_template_scope_class):
    vm_from_template_scope_class.stop(wait=True)
    return vm_from_template_scope_class


@pytest.fixture()
def virt_pod_info_from_prometheus(request, prometheus):
    """Get Virt Pod information from the recording rules (query) in the form of query_response dictionary.
    Extract Virt Pod name and it's values from the query_response dictionary and
    store it in the pod_details dictionary.

    Returns:
        set: It contains Pod names from the prometheus query result.
    """
    query_response = prometheus.query_sampler(
        query=request.param,
    )
    return {result["metric"]["pod"] for result in query_response}


@pytest.fixture()
def virt_pod_names_by_label(request, admin_client, hco_namespace):
    """Get pod names by a given label (request.param) in the list."""
    return [
        pod.name
        for pod in cluster_resource(Pod).get(
            dyn_client=admin_client,
            namespace=hco_namespace.name,
            label_selector=request.param,
        )
    ]


@pytest.fixture(scope="module")
def single_metrics_namespace(unprivileged_client):
    namespace_name = unique_name(name="test-metrics")
    yield from create_ns(unprivileged_client=unprivileged_client, name=namespace_name)


@pytest.fixture(scope="module")
def single_metric_vm(single_metrics_namespace):
    vm = create_vms(
        name_prefix="test-single-vm",
        namespace_name=single_metrics_namespace.name,
        vm_count=SINGLE_VM,
    )[0]
    running_vm(vm=vm)
    yield vm
    vm.clean_up()


@pytest.fixture()
def virt_up_metrics_values(request, prometheus):
    """Get value(int) from the 'up' recording rules(metrics)."""
    query_response = prometheus.query_sampler(
        query=request.param,
    )
    return int(query_response[0]["value"][1])


@pytest.fixture()
def vmi_domain_total_memory_bytes_metric_value_from_prometheus(
    prometheus, single_metric_vm
):
    return get_vmi_memory_domain_metric_value_from_prometheus(
        prometheus=prometheus,
        vmi_name=single_metric_vm.vmi.name,
        query=KUBEVIRT_VMI_MEMORY_DOMAIN_BYTE,
    )


@pytest.fixture()
def updated_dommemstat(single_metric_vm):
    run_vm_commands(
        vms=[single_metric_vm],
        commands=[
            "stress-ng --vm 1 --vm-bytes 512M --vm-populate --timeout 600s &>1 &"
        ],
    )
    # give the stress-ng command some time to build up load on the vm
    pause_unpause_dommemstat(vm=single_metric_vm)
    yield
    pause_unpause_dommemstat(vm=single_metric_vm, period=1)


@pytest.fixture()
def vmi_domain_total_memory_in_bytes_from_vm(single_metric_vm):
    return get_vmi_dommemstat_from_vm(
        vmi_dommemstat=single_metric_vm.vmi.get_dommemstat(),
        domain_memory_string="actual",
    )


@pytest.fixture()
def cluster_network_addons_operator_scaled_down_and_up(
    request, prometheus, hco_namespace
):
    metric_name = request.param
    deployment = Deployment(
        name=CLUSTER_NETWORK_ADDONS_OPERATOR, namespace=hco_namespace.name
    )
    initial_replicas = deployment.instance.spec.replicas
    deployment.scale_replicas(replica_count=0)
    deployment.wait_for_replicas(deployed=False)
    wait_for_metric_reset(
        prometheus=prometheus,
        metric_name=metric_name,
    )
    deployment.scale_replicas(replica_count=initial_replicas)
    deployment.wait_for_replicas(deployed=initial_replicas > 0)


@pytest.fixture()
def windows_dv_with_block_volume_mode(
    namespace,
    unprivileged_client,
    storage_class_with_block_volume_mode,
):
    with create_dv(
        dv_name="test-dv-windows-image",
        namespace=namespace.name,
        url=get_http_image_url(
            image_directory=Images.Windows.RAW_DIR, image_name=Images.Windows.WIN19_RAW
        ),
        size=Images.Windows.DEFAULT_DV_SIZE,
        storage_class=storage_class_with_block_volume_mode,
        client=unprivileged_client,
        volume_mode=DataVolume.VolumeMode.BLOCK,
    ) as dv:
        dv.wait_for_dv_success(timeout=TIMEOUT_30MIN)
        yield dv


@pytest.fixture()
def cloned_dv_from_block_to_fs(
    unprivileged_client,
    windows_dv_with_block_volume_mode,
    storage_class_with_filesystem_volume_mode,
):
    with create_dv(
        source=PVC,
        dv_name="cloned-test-dv-windows-image",
        namespace=windows_dv_with_block_volume_mode.namespace,
        source_pvc=windows_dv_with_block_volume_mode.name,
        source_namespace=windows_dv_with_block_volume_mode.namespace,
        size=windows_dv_with_block_volume_mode.size,
        storage_class=storage_class_with_filesystem_volume_mode,
        client=unprivileged_client,
        volume_mode=DataVolume.VolumeMode.FILE,
    ) as cdv:
        cdv.wait_for_status(
            status=DataVolume.Status.CLONE_IN_PROGRESS, timeout=TIMEOUT_2MIN
        )
        yield cdv


@pytest.fixture()
def running_cdi_worker_pod(cloned_dv_from_block_to_fs):
    for pod_name in [CDI_UPLOAD_TMP_PVC, SOURCE_POD]:
        wait_for_cdi_worker_pod(
            pod_name=pod_name,
            storage_ns_name=cloned_dv_from_block_to_fs.namespace,
        ).wait_for_status(status=Pod.Status.RUNNING, timeout=TIMEOUT_2MIN)


@pytest.fixture()
def restarted_cdi_dv_clone(
    unprivileged_client,
    cloned_dv_from_block_to_fs,
    running_cdi_worker_pod,
):
    restart_cdi_worker_pod(
        unprivileged_client=unprivileged_client,
        dv=cloned_dv_from_block_to_fs,
        pod_prefix=CDI_UPLOAD_TMP_PVC,
    )


@pytest.fixture()
def ready_uploaded_dv(unprivileged_client, namespace):
    with create_dv(
        source=UPLOAD_STR,
        dv_name=f"{UPLOAD_STR}-dv",
        namespace=namespace.name,
        storage_class=py_config["default_storage_class"],
        client=unprivileged_client,
    ) as dv:
        dv.wait_for_status(status=DataVolume.Status.UPLOAD_READY, timeout=TIMEOUT_2MIN)
        yield dv


@pytest.fixture()
def restarted_cdi_dv_upload(unprivileged_client, ready_uploaded_dv):
    restart_cdi_worker_pod(
        unprivileged_client=unprivileged_client,
        dv=ready_uploaded_dv,
        pod_prefix=CDI_UPLOAD_PRIME,
    )
    ready_uploaded_dv.wait_for_status(
        status=DataVolume.Status.UPLOAD_READY, timeout=TIMEOUT_2MIN
    )


@pytest.fixture()
def zero_clone_dv_restart_count(cloned_dv_from_block_to_fs):
    fail_if_not_zero_restartcount(dv=cloned_dv_from_block_to_fs)


@pytest.fixture()
def zero_upload_dv_restart_count(ready_uploaded_dv):
    fail_if_not_zero_restartcount(dv=ready_uploaded_dv)


@pytest.fixture(scope="class")
def kubevirt_vmi_phase_count_metric_no_value(prometheus):
    wait_for_no_metrics_value(
        prometheus=prometheus, metric_name=KUBEVIRT_VMI_PHASE_COUNT_STR
    )


@pytest.fixture(scope="class")
def cnv_vmi_status_running_count_metric_no_value(prometheus):
    wait_for_no_metrics_value(
        prometheus=prometheus, metric_name=CNV_VMI_STATUS_RUNNING_COUNT
    )


@pytest.fixture(scope="class")
def validated_preference_instance_type_of_target_vm(
    rhel_vm_with_instancetype_and_preference_for_cloning, cloning_job_scope_class
):
    with target_vm_from_cloning_job(cloning_job=cloning_job_scope_class) as target_vm:
        target_vm_instance_spec = target_vm.instance.spec
        assert (
            rhel_vm_with_instancetype_and_preference_for_cloning.vm_instance_type.name
            == target_vm_instance_spec.instancetype.name
        )
        assert (
            rhel_vm_with_instancetype_and_preference_for_cloning.vm_preference.name
            == target_vm_instance_spec.preference.name
        )
        yield target_vm


@pytest.fixture(scope="class")
def scaled_deployment_scope_class(request, hco_namespace):
    with scale_deployment_replicas(
        deployment_name=request.param["deployment_name"],
        replica_count=request.param["replicas"],
        namespace=hco_namespace.name,
    ):
        yield
