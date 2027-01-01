import logging

import pytest
from ocp_resources.prometheus_rule import PrometheusRule
from ocp_utilities.operators import TIMEOUT_5MIN
from timeout_sampler import TimeoutExpiredError, TimeoutSampler

from tests.observability.utils import get_olm_namespace
from utilities.constants import TIMEOUT_5SEC, VIRT_OPERATOR
from utilities.hco import ResourceEditorValidateHCOReconcile
from utilities.infra import scale_deployment_replicas
from utilities.monitoring import wait_for_firing_alert_clean_up
from utilities.ssp import wait_for_ssp_conditions
from utilities.virt import get_all_virt_pods_with_running_status

LOGGER = logging.getLogger(__name__)


@pytest.fixture()
def paused_ssp_operator(admin_client, hco_namespace, ssp_resource_scope_function):
    """
    Pause ssp-operator to avoid from reconciling any related objects
    """
    with ResourceEditorValidateHCOReconcile(
        patches={
            ssp_resource_scope_function: {
                "metadata": {"annotations": {"kubevirt.io/operator.paused": "true"}}
            }
        }
    ):
        yield
    wait_for_ssp_conditions(admin_client=admin_client, hco_namespace=hco_namespace)


@pytest.fixture()
def modified_metrics_timer(
    request, prometheus_k8s_rules_cnv, prometheus_existing_records
):
    """This fixture sets the timer to 5 min

    Some of metrics have 1hr timer so running tests too often may result in tests failing
    """
    rule_record = request.param
    assert [
        rule
        for rule in prometheus_existing_records
        if rule.get("record") == rule_record
    ], f"The record rule {rule_record} was not found in a Prometheus"

    for rule in prometheus_existing_records:
        if rule.get("record") == rule_record:
            rule.update({"expr": rule["expr"].replace("[1h]", "[5m]")})

    with ResourceEditorValidateHCOReconcile(
        patches={
            prometheus_k8s_rules_cnv: {
                "spec": {
                    "groups": [
                        {"name": "cnv.rules", "rules": prometheus_existing_records}
                    ]
                }
            }
        }
    ):
        yield


@pytest.fixture()
def prometheus_k8s_rules_cnv(hco_namespace):
    return PrometheusRule(name="prometheus-k8s-rules-cnv", namespace=hco_namespace.name)


@pytest.fixture()
def prometheus_existing_records(prometheus_k8s_rules_cnv):
    return prometheus_k8s_rules_cnv.instance.to_dict()["spec"]["groups"][0]["rules"]


@pytest.fixture(scope="class")
def disabled_virt_operator(admin_client, hco_namespace, disabled_olm_operator):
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
        sleep=TIMEOUT_5SEC,
        func=get_all_virt_pods_with_running_status,
        dyn_client=admin_client,
        hco_namespace=hco_namespace,
    )
    sample = None
    try:
        for sample in samples:
            if len(sample.keys()) == virt_pods_count_before_disabling_virt_operator:
                return True
    except TimeoutExpiredError:
        LOGGER.error(
            f"After restoring replicas for {VIRT_OPERATOR},"
            f"{virt_pods_with_running_status} virt pods were expected to be in running state."
            f"Here are available virt pods: {sample}"
        )
        raise


@pytest.fixture(scope="session")
def olm_namespace():
    return get_olm_namespace()


@pytest.fixture(scope="class")
def disabled_olm_operator(olm_namespace):
    with scale_deployment_replicas(
        deployment_name="olm-operator",
        namespace=olm_namespace.name,
        replica_count=0,
    ):
        yield


@pytest.fixture()
def alert_tested(prometheus, request):
    alert_dict = request.param
    yield alert_dict
    if alert_dict.get("check_alert_cleaned"):
        wait_for_firing_alert_clean_up(
            prometheus=prometheus, alert_name=alert_dict["alert_name"]
        )
