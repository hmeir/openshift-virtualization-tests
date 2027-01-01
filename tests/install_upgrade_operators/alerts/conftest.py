import pytest
from ocp_resources.cluster_role_binding import ClusterRoleBinding
from ocp_resources.resource import ResourceEditor
from ocp_resources.utils import LOGGER, TimeoutExpiredError, TimeoutSampler
from ocp_utilities.infra import cluster_resource

from tests.install_upgrade_operators.alerts.utils import (
    get_kubevirt_operator_role_binding_resource,
    wait_for_role_binding_resource,
    wait_kubevirt_operator_role_binding_resource,
)
from utilities.constants import TIMEOUT_5MIN, VIRT_OPERATOR
from utilities.infra import scale_deployment_replicas, wait_for_firing_alert_clean_up
from utilities.virt import get_all_virt_pods_with_running_status


CRITICAL_ALERTS_LIST = [
    "VirtApiRESTErrorsBurst",
    "VirtHandlerRESTErrorsBurst",
    "VirtControllerRESTErrorsBurst",
]

ROLE_BINDING_LIST = [
    "kubevirt-controller",
    "kubevirt-handler",
    "kubevirt-apiserver",
]


@pytest.fixture(scope="class")
def disabled_virt_operator_and_reconcile_role_binding(
    admin_client,
    prometheus,
    hco_namespace,
):
    virt_pods_with_running_status = get_all_virt_pods_with_running_status(
        dyn_client=admin_client, hco_namespace=hco_namespace
    )
    virt_pods_count_before_disabling_virt_operator = len(
        virt_pods_with_running_status.keys()
    )

    with scale_deployment_replicas(
        deployment_name=VIRT_OPERATOR,
        namespace=hco_namespace.name,
        replica_count=0,
    ):
        yield

    samples = TimeoutSampler(
        wait_timeout=TIMEOUT_5MIN,
        sleep=5,
        func=get_all_virt_pods_with_running_status,
        dyn_client=admin_client,
        hco_namespace=hco_namespace,
    )
    sample = None
    try:
        for sample in samples:
            if len(sample.keys()) == virt_pods_count_before_disabling_virt_operator:
                break
    except TimeoutExpiredError:
        LOGGER.error(
            f"After restoring replicas for {VIRT_OPERATOR},"
            f"{virt_pods_with_running_status} virt pods were expected to be in running state."
            f"Here are available virt pods:{sample}"
        )
        raise

    for role in ROLE_BINDING_LIST:
        wait_for_role_binding_resource(
            admin_client=admin_client,
            cluster_role_binding=role,
        )

    for alert in CRITICAL_ALERTS_LIST:
        wait_for_firing_alert_clean_up(prometheus=prometheus, alert_name=alert)


@pytest.fixture()
def removed_cluster_role_binding(
    request, disabled_virt_operator_and_reconcile_role_binding
):
    name = request.param
    binding_role = cluster_resource(ClusterRoleBinding)(
        name=name,
        cluster_role=name,
    )
    binding_role.clean_up()
    yield


@pytest.fixture()
def annotated_resource(request, hco_namespace):
    resource = cluster_resource(request.param["resource_type"])(
        name=request.param["name"],
        namespace=hco_namespace.name,
    )

    with ResourceEditor(
        patches={resource: {"metadata": {"annotations": request.param["annotations"]}}}
    ):
        yield


@pytest.fixture()
def kubevirt_operator_cluster_role_binding(admin_client):
    return get_kubevirt_operator_role_binding_resource(admin_client=admin_client)


@pytest.fixture()
def removed_kubevirt_operator_cluster_role_binding(
    admin_client, kubevirt_operator_cluster_role_binding
):
    labels = kubevirt_operator_cluster_role_binding.instance.metadata.labels
    subjects = kubevirt_operator_cluster_role_binding.instance.to_dict()["subjects"]
    crb_object = cluster_resource(ClusterRoleBinding)(
        name=kubevirt_operator_cluster_role_binding.name,
        cluster_role=kubevirt_operator_cluster_role_binding.name,
        subjects=subjects,
    )
    if kubevirt_operator_cluster_role_binding.exists:
        kubevirt_operator_cluster_role_binding.clean_up()
    yield
    crb_object.deploy(wait=True)
    ResourceEditor({crb_object: {"metadata": {"labels": labels}}}).update()
    wait_kubevirt_operator_role_binding_resource(admin_client=admin_client)


@pytest.fixture()
def virt_alert_tested(prometheus, request):
    alert = request.param
    yield alert
    wait_for_firing_alert_clean_up(prometheus=prometheus, alert_name=alert)
