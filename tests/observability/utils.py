import logging

from kubernetes.dynamic.exceptions import ResourceNotFoundError
from ocp_resources.namespace import Namespace
from timeout_sampler import TimeoutExpiredError, TimeoutSampler

from utilities.constants import TIMEOUT_4MIN, TIMEOUT_15SEC
from utilities.monitoring import get_metrics_value

LOGGER = logging.getLogger(__name__)

SSP_COMMON_TEMPLATES_MODIFICATION_REVERTED = "SSPCommonTemplatesModificationReverted"
SSP_HIGH_RATE_REJECTED_VMS = "SSPHighRateRejectedVms"


def validate_metrics_value(
    prometheus, metric_name, expected_value, timeout=TIMEOUT_4MIN
):
    samples = TimeoutSampler(
        wait_timeout=timeout,
        sleep=TIMEOUT_15SEC,
        func=get_metrics_value,
        prometheus=prometheus,
        metrics_name=metric_name,
    )
    try:
        for sample in samples:
            if sample:
                LOGGER.info(
                    f"metric: {metric_name} value is: {sample}, the expected value is {expected_value}"
                )
                if sample == expected_value:
                    LOGGER.info("Operator metrics value matches the expected value!")
                    return
    except TimeoutExpiredError:
        LOGGER.info(f"Operator metrics value: {sample}, expected: {expected_value}")
        raise


def get_olm_namespace():
    olm_ns = Namespace(name="openshift-operator-lifecycle-manager")
    if olm_ns.exists:
        return olm_ns
    raise ResourceNotFoundError(f"Namespace: {olm_ns.name} not found.")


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
