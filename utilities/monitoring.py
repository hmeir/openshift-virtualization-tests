import logging

from ocp_resources.utils import TimeoutExpiredError, TimeoutSampler

from utilities.constants import TIMEOUT_5MIN, TIMEOUT_5SEC, TIMEOUT_10MIN
from utilities.data_collector import collect_alerts_data, collect_cnv_information

LOGGER = logging.getLogger(__name__)


def wait_for_alert(prometheus, alert):
    sampler = TimeoutSampler(
        wait_timeout=TIMEOUT_10MIN,
        sleep=TIMEOUT_5SEC,
        func=prometheus.get_all_alerts_by_alert_name,
        alert_name=alert,
    )
    sample = None
    try:
        for sample in sampler:
            if sample:
                return sample
    except TimeoutExpiredError:
        LOGGER.error(f"Failed to get successful alert {alert}. Current data: {sample}")
        collect_cnv_information(get_crds=False)
        collect_alerts_data()
        raise


def validate_alert_cnv_labels(alerts, labels):
    mismatch_alerts = []
    LOGGER.info(f"Checking alerts: {alerts}")
    for alert in alerts:
        alert_labels = alert["labels"]
        for label in labels:
            LOGGER.info(f"Checking label {label} value is: {alert_labels[label]}")
            alert_label_value = alert_labels[label]
            if alert_label_value != labels[label]:
                LOGGER.error(
                    f"Expected {label} value : {labels[label]}, actual {label} value: {alert_label_value}"
                )
                mismatch_alerts.append(alert)
    assert not mismatch_alerts, f"Following alerts has missing CNV labels or mismatch in alert label: {mismatch_alerts}"


def wait_for_firing_alert_clean_up(prometheus, alert_name):
    samples = TimeoutSampler(
        wait_timeout=TIMEOUT_5MIN,
        sleep=TIMEOUT_5SEC,
        func=prometheus.get_firing_alerts,
        alert_name=alert_name,
    )
    try:
        for sample in samples:
            if not sample:
                return
    except TimeoutExpiredError:
        LOGGER.error(
            f"Alert: {alert_name} did not get clear in {TIMEOUT_5MIN} seconds."
        )
        raise
