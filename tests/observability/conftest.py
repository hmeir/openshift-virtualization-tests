import logging

import pytest
from ocp_resources.namespace import Namespace
from ocp_resources.prometheus_rule import PrometheusRule
from ocp_resources.resource import ResourceEditor
from ocp_resources.ssp import SSP

from tests.observability.constants import PDB_ALERT_NAME
from tests.utils import create_vms
from utilities.constants import (
    PENDING_STATE,
    TIMEOUT_2MIN,
)
from utilities.hco import ResourceEditorValidateHCOReconcile
from utilities.virt import running_vm

LOGGER = logging.getLogger(__name__)


@pytest.fixture(scope="class")
def paused_ssp_operator(admin_client, hco_namespace, ssp_resource_scope_class):
    """
    Pause ssp-operator to avoid from reconciling any related objects
    """
    with ResourceEditorValidateHCOReconcile(
        patches={ssp_resource_scope_class: {"metadata": {"annotations": {"kubevirt.io/operator.paused": "true"}}}},
        list_resource_reconcile=[SSP],
    ):
        yield


@pytest.fixture(scope="class")
def multiple_vms_created_and_alert_triggered(admin_client, prometheus, namespace):
    vms_list = create_vms(name_prefix="test-pdb-alert-silenced-vm", namespace_name=namespace.name, client=admin_client)
    for vm in vms_list:
        running_vm(vm=vm, wait_for_interfaces=False, check_ssh_connectivity=False)
    assert prometheus.wait_for_alert_by_state_sampler(
        alert_name=PDB_ALERT_NAME, state=PENDING_STATE, timeout=TIMEOUT_2MIN
    )
    yield vms_list
    for vm in vms_list:
        vm.clean_up()


@pytest.fixture()
def pdb_alert_prometheus_rule(request, admin_client, prometheus):
    alert_name = request.param
    namespaces = [ns.name for ns in Namespace.get(dyn_client=admin_client)]
    for ns in namespaces:
        rules = [prometheus_rule.name for prometheus_rule in PrometheusRule.get(namespace=ns)]
        if rules:
            for rule_name in rules:
                cnv_prometheus_rule_by_name = PrometheusRule(namespace=ns, name=rule_name)
                if [
                    alert.get("alert")
                    for group in cnv_prometheus_rule_by_name.instance.spec.groups
                    for alert in group["rules"]
                    if alert.get("alert") == alert_name
                ]:
                    return {"alert_name": alert_name, "prometheus_rule": cnv_prometheus_rule_by_name}


@pytest.fixture()
def alert_duration_until_firing_modified(pdb_alert_prometheus_rule):
    prometheus_rule = pdb_alert_prometheus_rule["prometheus_rule"]
    prometheus_rule_spec_modified = prometheus_rule.instance.spec.to_dict()
    if prometheus_rule_spec_modified.get("groups"):
        for group in prometheus_rule_spec_modified["groups"]:
            if group.get("rules"):
                for alert in group["rules"]:
                    if alert.get("alert") == pdb_alert_prometheus_rule["alert_name"] and alert["for"] != "1m":
                        alert["for"] = "1m"
    with ResourceEditor(patches={prometheus_rule: {"spec": prometheus_rule_spec_modified}}):
        yield
