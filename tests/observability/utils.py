import http
import logging

import requests
from bs4 import BeautifulSoup
from kubernetes.dynamic.exceptions import ResourceNotFoundError
from ocp_resources.namespace import Namespace
from timeout_sampler import TimeoutExpiredError, TimeoutSampler

from tests.observability.constants import (
    KUBEVIRT_HYPERCONVERGED_OPERATOR_HEALTH_STATUS,
    OPERATOR_HEALTH_IMPACT_VALUES,
)
from utilities.constants import TIMEOUT_2MIN, TIMEOUT_5SEC, TIMEOUT_10MIN
from utilities.data_collector import collect_alerts_data, collect_cnv_information
from utilities.monitoring import validate_alert_cnv_labels

NOT_PUBLISHED_MESSAGE = (
    "This documentation is a work in progress that aligns to preview releases of the next pending "
    "OpenShift Container Platform version"
)
LOGGER = logging.getLogger(__name__)


def get_health_metrics_value(prometheus, metrics_name):
    metric_results = prometheus.query_sampler(query=metrics_name)
    metric_values_list = [
        value for metric_val in metric_results for value in metric_val.get("value")
    ]
    return metric_values_list[1]


def validate_alerts(
    prometheus,
    alert_dict,
    timeout=TIMEOUT_10MIN,
    state="firing",
):
    alert_name = alert_dict.get("alert_name")
    alerts = None
    try:
        alerts = prometheus.wait_for_alert_by_state_sampler(
            alert_name=alert_name,
            timeout=alert_dict.get("timeout") if alert_dict.get("timeout") else timeout,
            state=alert_dict.get("state") if alert_dict.get("state") else state,
        )
    except TimeoutExpiredError:
        LOGGER.warning(
            f"Alert {alert_name} not found in firing state. Looking for it in different state."
        )
        alerts_not_firing = prometheus.get_all_alerts_by_alert_name(
            alert_name=alert_name
        )
        LOGGER.info(f"Alert: {alerts_not_firing}")
        if alerts_not_firing:
            alerts = alerts_not_firing
            LOGGER.info(
                f"Alert: {alert_name}, is not fired after {timeout}, but it is found in other state {alerts_not_firing}"
            )
        else:
            collect_cnv_information()
            collect_alerts_data()
            raise
    try:
        validate_alert_cnv_labels(
            alerts=alerts,
            labels=alert_dict.get("labels"),
        )
        wait_for_operator_health_metrics_value(
            prometheus=prometheus,
            health_impact_value=alert_dict["labels"].get("operator_health_impact"),
        )
    except TimeoutExpiredError:
        collect_cnv_information()
        collect_alerts_data()
        raise


def verify_no_listed_alerts_on_cluster(prometheus, alerts_list):
    """
    It gets a list of alerts and verifies that none of them are firing on a cluster.
    """
    fired_alerts = {}
    for alert in alerts_list:
        alerts_by_name = prometheus.get_all_alerts_by_alert_name(alert_name=alert)
        if alerts_by_name and alerts_by_name[0]["state"] == "firing":
            fired_alerts[alert] = alerts_by_name
    assert (
        not fired_alerts
    ), f"Alerts should not be fired on healthy cluster.\n {fired_alerts}"


def get_olm_namespace():
    olm_ns = Namespace(name="openshift-operator-lifecycle-manager")
    if olm_ns.exists:
        return olm_ns
    raise ResourceNotFoundError(f"Namespace: {olm_ns.name} not found.")


def wait_for_operator_health_metrics_value(prometheus, health_impact_value):
    samples = TimeoutSampler(
        wait_timeout=TIMEOUT_2MIN,
        sleep=TIMEOUT_5SEC,
        func=get_health_metrics_value,
        prometheus=prometheus,
        metrics_name=KUBEVIRT_HYPERCONVERGED_OPERATOR_HEALTH_STATUS,
    )
    operator_health_metrics_value = OPERATOR_HEALTH_IMPACT_VALUES[health_impact_value]
    LOGGER.info(
        f"Based on operator label, expected health metrics value: {operator_health_metrics_value}"
    )
    sample = None
    system_metrics_value = None
    try:
        for sample in samples:
            system_metrics_value = get_health_metrics_value(
                prometheus=prometheus, metrics_name="kubevirt_hco_system_health_status"
            )
            expected_heath_impact = max(
                system_metrics_value, operator_health_metrics_value
            )
            LOGGER.info(
                f"System metrics value: {system_metrics_value}, "
                f"expected health impact: {expected_heath_impact}"
            )
            if str(sample) == str(expected_heath_impact):
                return True
    except TimeoutExpiredError:
        LOGGER.info(f"Operator metrics value: {sample}")
        alerts = get_all_firing_alerts(prometheus=prometheus)
        LOGGER.info(f"All firing alerts:{alerts}")
        alerts_with_higher_health_impact = []
        for health_impact_number in alerts:
            if (
                health_impact_number > operator_health_metrics_value
                and alerts[health_impact_number]
            ):
                alerts_with_higher_health_impact.extend(alerts[health_impact_number])
        if alerts_with_higher_health_impact:
            LOGGER.warning(
                f"Current system metrics value: {system_metrics_value} and following "
                f"{len(alerts_with_higher_health_impact)} alerts are in firing state"
                f" with higher health impact values: {alerts_with_higher_health_impact}"
            )
            return True
        raise


def get_all_firing_alerts(prometheus):
    alerts = prometheus.alerts()["data"]["alerts"]
    firing_alerts = {}
    for alert in alerts:
        if alert["state"] == "firing":
            health_value = OPERATOR_HEALTH_IMPACT_VALUES[
                alert["labels"].get("operator_health_impact", "none")
            ]
            if health_value not in firing_alerts:
                firing_alerts[health_value] = []
            firing_alerts[health_value].append(alert["labels"]["alertname"])
    return firing_alerts


def validate_runbook_url_exists(url, alert_name=None, production=False):
    response = requests.get(url, allow_redirects=False)
    LOGGER.info(response)
    if response.status_code != http.HTTPStatus.OK:
        return f"{url} validation failed: {response}"
    if production:
        assert alert_name
        url_link = f"#virt-runbook-{alert_name}"
        if NOT_PUBLISHED_MESSAGE in response.text:
            LOGGER.error(
                f"{url} found with message {NOT_PUBLISHED_MESSAGE}: {response.content}"
            )
            return f"{url} not published yet."
        soup = BeautifulSoup(markup=response.content)
        for link in soup.findAll("a"):
            url_str = link.get("href")
            if url_str and url_str.endswith(url_link):
                LOGGER.info(f"Alert link is found : {link}")
                return
        LOGGER.warning(f"Alert url {url} not found for alert {alert_name}")
        return f"Alert url {url} not found"
