import logging

from ocp_resources.cluster_role_binding import ClusterRoleBinding
from ocp_resources.utils import TimeoutExpiredError, TimeoutSampler
from ocp_utilities.infra import cluster_resource

from utilities.constants import TIMEOUT_5SEC, TIMEOUT_8MIN, TIMEOUT_15MIN
from utilities.data_collector import collect_alerts_data, collect_cnv_information


LOGGER = logging.getLogger(__name__)


def wait_for_role_binding_resource(admin_client, cluster_role_binding):
    sampler = TimeoutSampler(
        wait_timeout=TIMEOUT_8MIN,
        sleep=TIMEOUT_5SEC,
        func=lambda: list(
            cluster_resource(ClusterRoleBinding).get(
                dyn_client=admin_client,
                name=cluster_role_binding,
                cluster_role=cluster_role_binding,
            )
        ),
    )
    try:
        for sample in sampler:
            if sample:
                return
    except TimeoutExpiredError:
        LOGGER.error(
            f"{cluster_role_binding} ClusterRoleBinding Resource doesn't exists."
        )
        raise


def get_kubevirt_operator_role_binding_resource(admin_client):
    crb_list = list(cluster_resource(ClusterRoleBinding).get(dyn_client=admin_client))
    for crb in crb_list:
        subjects = crb.instance.subjects
        if subjects and subjects[0].name == "kubevirt-operator":
            return crb


def wait_kubevirt_operator_role_binding_resource(admin_client):
    sampler = TimeoutSampler(
        wait_timeout=TIMEOUT_8MIN,
        sleep=5,
        func=get_kubevirt_operator_role_binding_resource,
        admin_client=admin_client,
    )

    try:
        for sample in sampler:
            if sample:
                return
    except TimeoutExpiredError:
        LOGGER.error("Kubevirt-operator ClusterRoleBinding not found")
        raise


def get_firing_alerts(prometheus, alert_name, timeout=TIMEOUT_15MIN):
    try:
        prometheus.wait_for_firing_alert_sampler(
            alert_name=alert_name,
            timeout=timeout,
        )
    except TimeoutExpiredError:
        collect_cnv_information(get_crds=False)
        collect_alerts_data()
        raise
