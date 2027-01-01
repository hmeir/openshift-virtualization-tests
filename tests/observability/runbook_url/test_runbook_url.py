import logging

import pytest

from tests.utils import validate_runbook_url_exists
from utilities.constants import CLUSTER_NETWORK_ADDONS_OPERATOR

LOGGER = logging.getLogger(__name__)


def get_downstream_runbook_url(alert_name):
    return f"https://github.com/openshift/runbooks/blob/master/alerts/openshift-virtualization-operator/{alert_name}.md"


def get_upstream_runbook_url(alert_name):
    return f"https://github.com/kubevirt/monitoring/blob/main/docs/runbooks/{alert_name}.md"


def get_doc_runbook_url(alert_name, version):
    return (
        f"https://docs.openshift.com/container-platform/{version}/virt"
        f"/monitoring/virt-runbooks.html#virt-runbook-{alert_name}"
    )


@pytest.fixture(scope="session")
def doc_version_str(cnv_version):
    return f"{cnv_version.major}.{cnv_version.minor}"


@pytest.mark.polarion("CNV-10083")
def test_runbook_upstream_urls(cnv_alerts_from_prometheus_rule):
    url_not_reachable = {}
    for alert in cnv_alerts_from_prometheus_rule:
        alert_name = alert.get("alert")
        url_not_reachable[alert_name] = validate_runbook_url_exists(
            url=get_upstream_runbook_url(alert_name=alert_name)
        )
    not_reachable_url = list(
        filter(
            lambda _alert_name: url_not_reachable[_alert_name] is not None,
            url_not_reachable,
        )
    )
    if not_reachable_url:
        LOGGER.error(
            f"Upstream runbook url not reachable for following CNV alerts: {not_reachable_url}"
        )
        raise AssertionError("CNV alerts with unreachable runbook urls found.")


@pytest.mark.polarion("CNV-10084")
def test_runbook_downstream_urls(cnv_alerts_from_prometheus_rule, doc_version_str):
    error_messages = []
    alerts_without_runbook = {}
    for alert in cnv_alerts_from_prometheus_rule:
        alert_name = alert.get("alert")
        runbook_url = alert["annotations"].get("runbook_url")
        expected_url = get_downstream_runbook_url(alert_name=alert_name)
        if (
            alert["labels"].get("kubernetes_operator_component")
            == CLUSTER_NETWORK_ADDONS_OPERATOR
        ):
            expected_url = get_doc_runbook_url(
                alert_name=alert_name, version=doc_version_str
            )
            LOGGER.info(
                f"{CLUSTER_NETWORK_ADDONS_OPERATOR} prometheusrule alerts: {alert_name}"
                f"Expected url: {expected_url}"
            )
        if not runbook_url or runbook_url != expected_url:
            LOGGER.error(
                f"For alert: {alert_name}, expected url: {expected_url}, actual url: {runbook_url}"
            )
            alerts_without_runbook[alert_name] = alert
        error = validate_runbook_url_exists(url=expected_url)
        if error:
            error_messages.append(error)
    if alerts_without_runbook:
        LOGGER.error(
            f"Runbook url missing for following CNV alerts: {alerts_without_runbook}"
        )
        raise AssertionError("CNV alerts with missing runbook url found.")
    if error_messages:
        message = f"Downstream runbook url validation failed for the followings: {error_messages}"
        LOGGER.error(message)
        raise AssertionError(message)
