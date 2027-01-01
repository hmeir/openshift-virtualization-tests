import json
import logging
import re
from multiprocessing import Process
from pprint import pformat

import requests
from deepdiff import DeepDiff
from ocp_resources.cluster_operator import ClusterOperator
from ocp_resources.cluster_service_version import ClusterServiceVersion
from ocp_resources.cluster_version import ClusterVersion
from ocp_resources.pod import Pod
from ocp_resources.resource import Resource
from ocp_resources.utils import TimeoutExpiredError, TimeoutSampler
from ocp_wrapper_data_collector.data_collector import (
    collect_resources_yaml_instance,
    write_to_file,
)
from openshift.dynamic.exceptions import NotFoundError, ResourceNotFoundError
from packaging.version import Version
from pyhelper_utils.shell import run_command
from pytest_testconfig import py_config
from requests import HTTPError, Timeout, TooManyRedirects

from tests.install_upgrade_operators.constants import CNV_VERSION_EXPLORER_URL
from tests.install_upgrade_operators.utils import wait_for_install_plan
from tests.upgrade_params import EUS
from tests.utils import get_hco_version_name
from utilities.constants import (
    BASE_EXCEPTIONS_DICT,
    BREW_REGISTERY_SOURCE,
    HCO_CATALOG_SOURCE,
    IMAGE_CRON_STR,
    TIMEOUT_2MIN,
    TIMEOUT_5SEC,
    TIMEOUT_10MIN,
    TIMEOUT_10SEC,
    TIMEOUT_20MIN,
    TIMEOUT_30MIN,
    TIMEOUT_30SEC,
    TIMEOUT_180MIN,
    TSC_FREQUENCY,
    NamespacesNames,
)
from utilities.data_collector import get_data_collector_dict
from utilities.hco import wait_for_hco_conditions, wait_for_hco_version
from utilities.infra import (
    cluster_resource,
    get_clusterversion,
    get_csv_by_name,
    get_deployments,
    get_pod_by_name_prefix,
    get_pods,
    wait_for_consistent_resource_conditions,
)
from utilities.operator import (
    approve_install_plan,
    update_image_in_catalog_source,
    update_subscription_source,
    wait_for_mcp_update_completion,
)


LOGGER = logging.getLogger(__name__)
TIER_2_PODS_TYPE = "tier-2"
FIRING_STATE = "firing"
EUS_TO_EUS_EXCEPTIONS = (ValueError, TimeoutExpiredError, ResourceNotFoundError)


def wait_for_pod_replacement(dyn_client, hco_namespace, pod_name, related_images):
    """
    Wait for a new pod to be created and running


    Args:
        dyn_client (DynamicClient): OCP Client to use
        hco_namespace (Namespace): HCO namespace
        pod_name (str): Pod name
        related_images (dict): "image" and "strategy" information

    Raises:
        TimeoutExpiredError: if a pod with the expected image is not created or if the pod is not running.
    """

    def _is_expected_pod_image(_dyn_client, _pod_name, _hco_namespace, _related_images):
        _pods = get_pod_by_name_prefix(
            dyn_client=_dyn_client,
            pod_prefix=_pod_name,
            namespace=_hco_namespace,
            get_all=True,
        )
        _replaced_pods = [
            _pod
            for _pod in _pods
            if _pod.instance.spec.containers[0].image in _related_images
        ]

        if len(_pods) == len(_replaced_pods):
            return _replaced_pods
        LOGGER.warning(
            f"{len(_pods)}/{len(_replaced_pods)} {_pod_name} pods has been replaced."
        )

    LOGGER.info(f"Verify new pod {pod_name} replacement.")

    new_pod_sampler = TimeoutSampler(
        wait_timeout=TIMEOUT_30MIN,
        sleep=1,
        func=_is_expected_pod_image,
        _dyn_client=dyn_client,
        _pod_name=pod_name,
        _hco_namespace=hco_namespace,
        _related_images=related_images,
    )

    new_pods = []
    try:
        for pods in new_pod_sampler:
            if pods:
                new_pods = pods
                break
    except TimeoutExpiredError:
        LOGGER.error(
            f"For {pod_name} type new pods are not created, expected: {related_images}"
        )
        raise
    for new_pod in new_pods:
        status_running = new_pod.Status.RUNNING
        LOGGER.info(f"Wait for {new_pod.name} to be {status_running}")
        new_pod.wait_for_status(status=status_running, timeout=TIMEOUT_30MIN)


def wait_for_pods_replacement_by_type(
    dyn_client, hco_namespace, related_images, pod_list
):
    LOGGER.info("Wait for pod replacement.")
    processes = []
    for pod_name in pod_list:
        sub_process = Process(
            name=pod_name,
            target=wait_for_pod_replacement,
            kwargs={
                "dyn_client": dyn_client,
                "hco_namespace": hco_namespace,
                "pod_name": pod_name,
                "related_images": related_images,
            },
        )
        processes.append(sub_process)
        sub_process.start()

    for process in processes:
        process.join()

    failed_processes = {
        process.name: process.exitcode for process in processes if process.exitcode != 0
    }
    assert (
        not failed_processes
    ), f"Failures during operator pods replacement. Failed processes={failed_processes}"


def wait_for_expected_pods_exist(
    dyn_client,
    hco_namespace,
    expected_images,
):
    """
    Verifies that only pods with expected images (taken from target CSV) exist.

    Args:
        dyn_client (DynamicClient): OCP Client to use
        hco_namespace (Namespace): HCO namespace
        expected_images (list): of expected images

    Raises:
        AssertionError if there are pods' images which do not match the expected images list
    """
    LOGGER.info("Verify all cnv pods have the right image and no leftover pods exist")

    samples = TimeoutSampler(
        wait_timeout=TIMEOUT_10MIN,
        sleep=TIMEOUT_10SEC,
        func=get_pods_with_mismatch_image,
        dyn_client=dyn_client,
        hco_namespace=hco_namespace,
        expected_images=expected_images,
    )
    sample = None
    try:
        for sample in samples:
            if not sample:
                return
            else:
                LOGGER.info(
                    f"Following pods images are waiting to be replaced: {sample}"
                )
    except TimeoutExpiredError:
        LOGGER.error(
            f"The following pods images were not replaced / removed: {sample}."
            f"Expected images: {expected_images}"
        )
        raise


def get_pods_with_mismatch_image(dyn_client, hco_namespace, expected_images):
    cnv_pods = get_pods(dyn_client=dyn_client, namespace=hco_namespace)
    mismatching_pods = {}
    for pod in cnv_pods:
        pod_instance = pod.instance
        if pod_instance.spec.containers[0].image not in expected_images and not (
            IMAGE_CRON_STR in pod.name
            or pod_instance.status.phase in pod.Status.SUCCEEDED
        ):
            mismatching_pods[pod.name] = {
                pod_instance.spec.containers[0].image: pod_instance.status.phase
            }
    LOGGER.info(f"Mismatch pod: {mismatching_pods}")
    return mismatching_pods


def get_nodes_taints(nodes):
    """
    Capture taints information out of all nodes and create a dictionary.

    Args:
        nodes (list): list of Node objects

    Returns:
        nodes_dict (dict): dictionary containing taints information associated with every nodes
    """
    return {node.name: node.instance.spec.taints for node in nodes}


def verify_cnv_pods_are_running(dyn_client, hco_namespace):
    def _get_pods_that_are_not_running():
        return [
            pod.name
            for pod in get_pods(
                dyn_client=dyn_client,
                namespace=hco_namespace,
            )
            if pod.status
            not in (Pod.Status.RUNNING, Pod.Status.COMPLETED, Pod.Status.SUCCEEDED)
        ]

    samples = TimeoutSampler(
        wait_timeout=TIMEOUT_10MIN,
        sleep=TIMEOUT_10SEC,
        func=_get_pods_that_are_not_running,
    )
    sample = None
    try:
        for sample in samples:
            if not sample:
                return
    except TimeoutExpiredError:
        LOGGER.error(f"Some pods are not running: {sample}.")
        raise


def verify_nodes_taints_after_upgrade(nodes, nodes_taints_before_upgrade):
    """
    Verify that none of the nodes taints changed after cnv upgrade

    Args:
        nodes (list): list of Node objects
        nodes_taints_before_upgrade(dict): dictionary containing node taints
    """
    nodes_taints_after_upgrade = get_nodes_taints(nodes=nodes)
    taint_diff = {
        node_name: {
            "before": nodes_taints_before_upgrade[node_name],
            "after": nodes_taints_after_upgrade[node_name],
        }
        for node_name in nodes_taints_after_upgrade
        if nodes_taints_after_upgrade[node_name]
        != nodes_taints_before_upgrade[node_name]
    }
    assert not taint_diff, f"Mismatch in node taints found after upgrade: {taint_diff}"


def get_nodes_labels(nodes, cnv_upgrade):
    """
    Based on cnv_upgrade type being used, this function captures appropriate labels information from the nodes.
    For ocp upgrade, any labels containing Resource.ApiGroup.KUBEVIRT_IO string would be collected to ensure such
    labels remains unaltered post ocp upgrade, while for cnv upgrade non-cnv labels would be checked to ensure no
    accidental modification happened to those during upgrade.
    Please note: node.labels are tuples

    Args:
        nodes (list): list of Node objects
        cnv_upgrade (bool): True if cnv upgrade else False

    Returns:
        nodes_dict (dict): dictionary containing labels and taints information associated with every nodes
    """
    return {
        node.name: {
            label_key: label_value
            for label_key, label_value in node.labels
            if (cnv_upgrade and Resource.ApiGroup.KUBEVIRT_IO not in label_key)
            or (
                not cnv_upgrade
                and Resource.ApiGroup.KUBEVIRT_IO in label_key
                and TSC_FREQUENCY not in label_key
            )
        }
        for node in nodes
    }


def verify_nodes_labels_after_upgrade(nodes, nodes_labels_before_upgrade, cnv_upgrade):
    """
    Validate that node labels after upgrade are as expected, in case of y stream upgrade ensures that expected changes
    in node labels don't cause failure

    Args:
        nodes (list): List of node objects
        nodes_labels_before_upgrade (dict): dictionary containing labels of all nodes in the cluster
        cnv_upgrade (boolean): indicates if a given upgrade is ocp or cnv upgrade

    Raises:
        AssertionError: Asserts on node label mismatch
    """
    nodes_labels_after_upgrade = get_nodes_labels(nodes=nodes, cnv_upgrade=cnv_upgrade)
    nodes_changed = [
        node_with_label_diff
        for node_name in nodes_labels_after_upgrade
        if (
            node_with_label_diff := get_node_with_label_value_diff(
                labels_before_upgrade=nodes_labels_before_upgrade[node_name],
                labels_after_upgrade=nodes_labels_after_upgrade[node_name],
                node_name=node_name,
            )
        )
    ]
    assert (
        not nodes_changed
    ), f"Mismatch in the following nodes labels after upgrade: {nodes_changed}"


def get_node_with_label_value_diff(
    labels_before_upgrade, labels_after_upgrade, node_name
):
    """
    Logging the labels values changes by category for a specific node.

    Args:
        labels_before_upgrade(dict): before upgrade labels values.
        labels_after_upgrade(dict): after upgrade labels values.
        node_name(string): the name of the node.

    Returns:
        string: the name of the node.
    """
    diff_dict = DeepDiff(
        t1=labels_before_upgrade, t2=labels_after_upgrade, verbose_level=2
    )
    if diff_dict:
        format_dict_output(diff_dict=diff_dict)
        LOGGER.error(f"Mismatch for {node_name}:\n" f"{pformat(diff_dict)}")
        return node_name


def format_dict_output(diff_dict):
    # removes the '[root]' chars around each label name
    for key, labels_dict in diff_dict.items():
        formatted_labels_dict = {
            label_name.lstrip("root[").strip("']"): label_value
            for label_name, label_value in labels_dict.items()
        }
        diff_dict.update({key: formatted_labels_dict})


def wait_for_hco_upgrade(dyn_client, hco_namespace, cnv_target_version):
    LOGGER.info(f"Wait for HCO version to be updated to {cnv_target_version}.")
    wait_for_hco_version(
        client=dyn_client,
        hco_ns_name=hco_namespace.name,
        cnv_version=cnv_target_version,
    )
    LOGGER.info("Wait for HCO stable conditions after upgrade")
    wait_for_hco_conditions(
        admin_client=dyn_client,
        hco_namespace=hco_namespace,
        wait_timeout=TIMEOUT_20MIN,
    )


def wait_for_post_upgrade_deployments_replicas(dyn_client, hco_namespace):
    LOGGER.info("Wait for deployments replicas.")
    for deployment in get_deployments(
        admin_client=dyn_client, namespace=hco_namespace.name
    ):
        deployment.wait_for_replicas(timeout=TIMEOUT_10MIN)


def verify_upgrade_cnv(dyn_client, hco_namespace, expected_images):
    LOGGER.info("Wait for HCO stable conditions after upgrade")
    wait_for_hco_conditions(
        admin_client=dyn_client,
        hco_namespace=hco_namespace,
        wait_timeout=TIMEOUT_30MIN,
    )
    wait_for_post_upgrade_deployments_replicas(
        dyn_client=dyn_client, hco_namespace=hco_namespace
    )

    wait_for_expected_pods_exist(
        dyn_client=dyn_client,
        hco_namespace=hco_namespace,
        expected_images=expected_images,
    )


def approve_cnv_upgrade_install_plan(
    dyn_client, hco_namespace, hco_target_version, is_production_source
):
    LOGGER.info("Get the upgrade install plan.")
    LOGGER.info(f"HCO TARGET VERSION: {hco_target_version}")
    install_plan = wait_for_install_plan(
        dyn_client=dyn_client,
        hco_namespace=hco_namespace,
        hco_target_version=hco_target_version,
        is_production_source=is_production_source,
    )

    LOGGER.info(
        f"Approve the upgrade install plan {install_plan.name} to trigger the upgrade."
    )
    approve_install_plan(install_plan=install_plan)


def wait_for_cluster_version_stable_conditions(admin_client):
    wait_for_consistent_resource_conditions(
        dynamic_client=admin_client,
        expected_conditions={
            Resource.Condition.AVAILABLE: Resource.Condition.Status.TRUE,
            Resource.Condition.PROGRESSING: Resource.Condition.Status.FALSE,
            Resource.Condition.FAILING: Resource.Condition.Status.FALSE,
        },
        resource_kind=ClusterVersion,
        condition_key1="type",
        condition_key2="status",
        polling_interval=30,
        exceptions_dict={
            **BASE_EXCEPTIONS_DICT,
            NotFoundError: [],
            ResourceNotFoundError: [],
        },
    )


def wait_for_cluster_version_state_and_version(cluster_version, target_ocp_version):
    def _cluster_version_state_and_version(_cluster_version, _target_ocp_version):
        cluster_version_status_history = _cluster_version.instance.status.history[0]
        LOGGER.info(f"clusterversion status.histroy: {cluster_version_status_history}")
        return (
            cluster_version_status_history.state == _cluster_version.Status.COMPLETED
            and cluster_version_status_history.version == target_ocp_version
        )

    try:
        for sample in TimeoutSampler(
            wait_timeout=TIMEOUT_180MIN,
            sleep=10,
            func=_cluster_version_state_and_version,
            _cluster_version=cluster_version,
            _target_ocp_version=target_ocp_version,
        ):
            if sample:
                return

    except TimeoutExpiredError:
        LOGGER.error(
            "Timeout reached while upgrading OCP. "
            f"clusterversion conditions: {cluster_version.instance.status.conditions}"
        )
        data_collector_dict = get_data_collector_dict()
        collect_resources_yaml_instance(
            resources_to_collect=[ClusterOperator],
            base_directory=data_collector_dict["data_collector_base_directory"],
        )
        raise


def verify_upgrade_ocp(
    admin_client,
    target_ocp_version,
    machine_config_pools_list,
    initial_mcp_conditions,
    nodes,
):
    wait_for_cluster_version_state_and_version(
        cluster_version=get_clusterversion(dyn_client=admin_client),
        target_ocp_version=target_ocp_version,
    )
    wait_for_mcp_update_completion(
        machine_config_pools_list=machine_config_pools_list,
        initial_mcp_conditions=initial_mcp_conditions,
        nodes=nodes,
        timeout=TIMEOUT_180MIN,
    )

    wait_for_cluster_version_stable_conditions(
        admin_client=admin_client,
    )


def get_all_cnv_alerts(prometheus, file_name, base_directory):
    cnv_alerts = []
    alerts_fired = prometheus.alerts["data"].get("alerts")
    for alert in alerts_fired:
        if (
            alert["labels"].get("kubernetes_operator_part_of")
            and alert["labels"]["kubernetes_operator_part_of"] == "kubevirt"
        ):
            cnv_alerts.append(alert)

    write_to_file(
        base_directory=base_directory,
        file_name=file_name,
        content=json.dumps(cnv_alerts),
    )
    return cnv_alerts


def get_alerts_fired_during_upgrade(prometheus, before_upgrade_alerts, base_directory):
    after_upgrade_alerts = get_all_cnv_alerts(
        prometheus=prometheus,
        file_name="after_upgrade_alerts.json",
        base_directory=base_directory,
    )
    before_upgrade_alert_names = [
        alert["labels"]["alertname"] for alert in before_upgrade_alerts
    ]
    fired_during_upgrade = []
    for alert in after_upgrade_alerts:
        alert_name = alert["labels"]["alertname"]
        if alert_name in before_upgrade_alert_names:
            continue
        LOGGER.info(
            f"Alert {alert_name}, state: {alert['state']} fired during upgrade."
        )
        fired_during_upgrade.append(alert)
    return fired_during_upgrade


def process_alerts_fired_during_upgrade(prometheus, fired_alerts_during_upgrade):
    pending_alerts = []
    for alert in fired_alerts_during_upgrade:
        if alert["state"] == "pending":
            pending_alerts.append(alert["labels"]["alertname"])

    LOGGER.info(f"Pending alerts: {pending_alerts}")
    if pending_alerts:
        # wait for the pending alerts to be fired within 10 minutes, since pending alerts would be part of alerts fired
        # during upgrade, we don't need to fail, if pending alerts did not fire.
        wait_for_pending_alerts_to_fire(
            prometheus=prometheus, pending_alerts=pending_alerts
        )


def wait_for_pending_alerts_to_fire(pending_alerts, prometheus):
    def _get_fired_alerts(_all_alerts, _alert_list):
        current_firing_alerts = []
        current_pending_alerts = []
        for _alert in _all_alerts:
            if (
                not _alert["labels"].get("kubernetes_operator_part_of")
                or _alert["labels"]["kubernetes_operator_part_of"] != "kubevirt"
            ):
                continue
            _alert_name = _alert["labels"]["alertname"]
            if _alert["state"] == FIRING_STATE:
                current_firing_alerts.append(_alert_name)
            elif _alert["state"] == "pending":
                current_pending_alerts.append(_alert_name)

        not_fired = [
            _alert for _alert in _alert_list if _alert not in current_firing_alerts
        ]
        LOGGER.warning(
            f"Out of {_alert_list}, following alerts are still not fired: {not_fired}"
        )
        return not_fired

    _pending_alerts = pending_alerts
    sampler = TimeoutSampler(
        wait_timeout=TIMEOUT_10MIN,
        sleep=2,
        func=_get_fired_alerts,
        _all_alerts=prometheus.alerts["data"].get("alerts"),
        _alert_list=_pending_alerts,
    )
    try:
        for sample in sampler:
            if not sample:
                return
            _pending_alerts = sample
            LOGGER.warning(f"Waiting on alerts: {_pending_alerts}")
    except TimeoutExpiredError:
        LOGGER.error(
            f"Out of {pending_alerts}, following alerts did not get to {FIRING_STATE}: {_pending_alerts}"
        )


def query_version_explorer(api_end_point, query_string):
    try:
        response = requests.get(
            url=f"{CNV_VERSION_EXPLORER_URL}/{api_end_point}?{query_string}",
            verify=False,
            timeout=TIMEOUT_30SEC,
        )
        response.raise_for_status()
    except (HTTPError, ConnectionError, Timeout, TooManyRedirects) as ex:
        LOGGER.error(f"Error occurred: {ex}")
        return None
    return response.json()


def wait_for_version_explorer_response(api_end_point, query_string):
    version_explorer_sampler = TimeoutSampler(
        wait_timeout=TIMEOUT_2MIN,
        sleep=TIMEOUT_30SEC,
        func=query_version_explorer,
        api_end_point=api_end_point,
        query_string=query_string,
    )
    for sample in version_explorer_sampler:
        if sample:
            return sample


def stable_channel_released_to_prod(channels):
    """Check if any channel entry is stable and released to prod."""
    return any(
        item.get("channel") == "stable" and item.get("released_to_prod")
        for item in channels
    )


def get_upgrade_path(target_version, channel="stable"):
    return wait_for_version_explorer_response(
        api_end_point="GetUpgradePath",
        query_string=f"targetVersion={target_version}&channel={channel}",
    )


def find_path_with_start_version(paths, start_version):
    """Find an upgrade path entry matching start_version."""
    for path in paths:
        if str(path["startVersion"]).lstrip("v") == start_version:
            return path
    return None


def get_stable_released_builds(minor_version):
    """Return stable released builds for a minor version, sorted newest-first."""
    builds = wait_for_version_explorer_response(
        api_end_point="GetReleasedBuilds",
        query_string=f"minor_version={minor_version}&stage=false",
    )["builds"]
    stable_builds = sorted(
        [
            build
            for build in builds
            if stable_channel_released_to_prod(channels=build["channels"])
        ],
        key=lambda build: Version(version=build["csv_version"]),
        reverse=True,
    )
    assert stable_builds, f"No stable released builds for {minor_version}"
    return stable_builds


def convert_iib_to_brew_registry(iib_url):
    """Convert any IIB URL to use brew.registry.redhat.io."""
    iib_number = iib_url.split(":")[-1]
    return f"{BREW_REGISTERY_SOURCE}/rh-osbs/iib:{iib_number}"


def get_stable_channel_iib(build):
    """Extract the released-to-prod stable channel IIB URL from a build, using brew registry."""
    stable_entry = next(
        (
            item
            for item in build["channels"]
            if item.get("channel") == "stable" and item.get("released_to_prod")
        ),
        None,
    )
    if not stable_entry:
        raise ValueError(f"No stable released channel entry in build: {build}")
    return convert_iib_to_brew_registry(iib_url=stable_entry["iib"])


def build_version_images(
    versions, target_version, target_cnv_image_url, released_builds, channel="stable"
):
    """Build a {version: {"cnv_image_url": ..., "channel": ...}} dict for each version in the upgrade path.

    Resolves IIB URLs from released_builds (GetReleasedBuilds API) for hop versions.
    All IIB URLs are converted to brew.registry.redhat.io.
    """
    builds_by_version = {
        build["csv_version"].lstrip("v"): build for build in released_builds
    }
    images = {}
    for raw_version in versions:
        version = raw_version.lstrip("v")
        if version == target_version:
            images[version] = {
                "cnv_image_url": convert_iib_to_brew_registry(
                    iib_url=target_cnv_image_url
                ),
                "channel": channel,
            }
        else:
            build = builds_by_version.get(version)
            assert build, (
                f"No released build found for hop version {version}. "
                f"Available released versions: {list(builds_by_version.keys())}"
            )
            images[version] = {
                "cnv_image_url": get_stable_channel_iib(build=build),
                "channel": channel,
            }
    return images


def find_intermediate_cnv_versions(
    current_version, target_version, target_channel="stable"
):
    """Find the intermediate CNV versions for an EUS-to-EUS upgrade.

    Walks stable z-streams for the intermediate minor (current+1) from latest to oldest,
    picks the first valid startVersion in the target's upgrade path, then resolves the
    hop versions required to reach the intermediate version (independent of the exact
    current z-stream, since running builds may not be individually listed).

    Returns:
        Tuple of (non_eus_images, target_step).
    """
    target_paths = get_upgrade_path(
        target_version=target_version, channel=target_channel
    )["path"]
    assert (
        target_paths
    ), f"No upgrade paths for {target_version} on {target_channel} channel"

    current = Version(version=current_version)
    intermediate_minor = f"{current.major}.{current.minor + 1}"
    stable_builds = get_stable_released_builds(minor_version=intermediate_minor)

    for build in stable_builds:
        intermediate_version = build["csv_version"].lstrip("v")
        target_step = find_path_with_start_version(
            paths=target_paths, start_version=intermediate_version
        )
        if not target_step:
            continue

        LOGGER.info(
            f"Using {intermediate_version} as intermediate version for EUS upgrade to {target_version}"
        )
        intermediate_iib = get_stable_channel_iib(build=build)

        # The required hop versions towards `intermediate_version` are the same regardless of
        # the exact starting z-stream, so we don't look up `current_version` here; some running
        # z-streams (e.g. custom/unlisted builds) may not have their own entry in the response.
        intermediate_paths = get_upgrade_path(
            target_version=intermediate_version, channel="stable"
        )["path"]
        assert (
            intermediate_paths
        ), f"No upgrade paths for {intermediate_version} on stable channel"
        non_eus_images = build_version_images(
            versions=intermediate_paths[0]["versions"],
            target_version=intermediate_version,
            target_cnv_image_url=intermediate_iib,
            released_builds=stable_builds,
        )

        return non_eus_images, target_step

    raise AssertionError(
        f"No valid intermediate in {intermediate_minor} for upgrade to {target_version}"
    )


def build_eus_upgrade_path_dict(
    current_cnv_version,
    target_cnv_version,
    target_channel="stable",
    target_cnv_image_url=None,
):
    """Build the EUS-to-EUS upgrade path with IIB images for each phase."""
    assert target_cnv_image_url, "target_cnv_image_url is required for EUS upgrade path"
    non_eus_images, target_step = find_intermediate_cnv_versions(
        current_version=current_cnv_version,
        target_version=target_cnv_version,
        target_channel=target_channel,
    )
    target_version_parsed = Version(version=target_cnv_version)
    target_released_builds = get_stable_released_builds(
        minor_version=f"{target_version_parsed.major}.{target_version_parsed.minor}"
    )
    eus_images = build_version_images(
        versions=target_step["versions"],
        target_version=target_cnv_version,
        target_cnv_image_url=target_cnv_image_url,
        released_builds=target_released_builds,
        channel=target_channel,
    )
    upgrade_path = {"non-eus": non_eus_images, EUS: eus_images}
    LOGGER.info(f"Upgrade path for EUS-to-EUS upgrade: {upgrade_path}")
    return upgrade_path


def extract_ocp_version_from_ocp_image(ocp_image_url):
    """
    Extract the OCP version from the OCP URL input.

    Expected inputs / output examples:
      quay.io/openshift-release-dev/ocp-release:4.10.9-x86_64 -> 4.10.9
      quay.io/openshift-release-dev/ocp-release:4.10.0-rc.6-x86_64 -> 4.10.0-rc.6
      registry.ci.openshift.org/ocp/release:4.11.0-0.nightly-2022-04-01-172551 -> 4.11.0-0.nightly-2022-04-01-172551
      registry.ci.openshift.org/ocp/release:4.11.0-0.ci-2022-04-06-165430 -> 4.11.0-0.ci-2022-04-06-165430
    """
    ocp_version_match = re.search(r"release:(.*?)(?:-x86_64$|$)", ocp_image_url)
    ocp_version = ocp_version_match.group(1) if ocp_version_match else None
    assert (
        ocp_version
    ), f"Cannot extract OCP version. OCP image url: {ocp_image_url} is invalid"
    LOGGER.info(f"OCP version {ocp_version} extracted from ocp image: {ocp_version}")
    return ocp_version


def run_ocp_upgrade_command(ocp_image_url):
    LOGGER.info(f"Executing OCP upgrade command to image {ocp_image_url}")
    rc, out, err = run_command(
        command=[
            "oc",
            "adm",
            "upgrade",
            "--force=true",
            "--allow-explicit-upgrade",
            "--allow-upgrade-with-warnings",
            "--to-image",
            ocp_image_url,
        ],
        verify_stderr=False,
    )
    assert rc, f"OCP upgrade command failed. out: {out}. err: {err}"


def perform_cnv_upgrade(
    admin_client,
    cnv_image_url,
    cr_name,
    hco_namespace,
    cnv_target_version,
    subscription=None,
    subscription_source=None,
    subscription_channel=None,
):
    hco_version = get_hco_version_name(cnv_target_version=cnv_target_version)

    if subscription or subscription_source or subscription_channel:
        assert (
            subscription and subscription_source and subscription_channel
        ), "subscription, subscription_source, and subscription_channel must all be provided together"
        update_subscription_source(
            subscription=subscription,
            subscription_source=subscription_source,
            subscription_channel=subscription_channel,
        )

    LOGGER.info("Updating image in CatalogSource")
    update_image_in_catalog_source(
        dyn_client=admin_client,
        image=cnv_image_url,
        catalog_source_name=HCO_CATALOG_SOURCE,
        cr_name=cr_name,
    )
    LOGGER.info("Approving CNV InstallPlan")
    approve_cnv_upgrade_install_plan(
        dyn_client=admin_client,
        hco_namespace=hco_namespace.name,
        hco_target_version=hco_version,
        is_production_source=False,
    )
    LOGGER.info("Waiting for target CSV")
    target_csv = wait_for_target_csv(
        admin_client=admin_client,
        hco_target_version=hco_version,
        hco_namespace=hco_namespace,
    )
    LOGGER.info("Waiting for CSV status to be SUCCEEDED")
    target_csv.wait_for_status(
        status=target_csv.Status.SUCCEEDED,
        timeout=TIMEOUT_10MIN,
        stop_status="fakestatus",
    )
    LOGGER.info(f"Wait for HCO version to be updated to {cnv_target_version}.")
    wait_for_hco_version(
        client=admin_client,
        hco_ns_name=hco_namespace.name,
        cnv_version=cnv_target_version,
    )
    LOGGER.info("Wait for HCO stable conditions after upgrade")
    wait_for_hco_conditions(
        admin_client=admin_client,
        hco_namespace=hco_namespace,
        wait_timeout=TIMEOUT_20MIN,
    )


def wait_for_target_csv(admin_client, hco_namespace, hco_target_version):
    LOGGER.info(f"Wait for new CSV: {hco_target_version}")
    csv_sampler = TimeoutSampler(
        wait_timeout=TIMEOUT_10MIN,
        sleep=TIMEOUT_5SEC,
        func=get_csv_by_name,
        admin_client=admin_client,
        namespace=hco_namespace.name,
        csv_name=hco_target_version,
    )
    try:
        for csv in csv_sampler:
            if csv:
                return csv
    except TimeoutExpiredError:
        data_collector_dict = get_data_collector_dict()
        collect_resources_yaml_instance(
            resources_to_collect=[ClusterServiceVersion],
            base_directory=data_collector_dict["data_collector_base_directory"],
        )
        raise


def wait_for_hco_csv_creation(admin_client, hco_namespace, hco_target_version):
    LOGGER.info(f"Wait for new CSV {hco_target_version} to be created")
    csv_sampler = TimeoutSampler(
        wait_timeout=TIMEOUT_10MIN,
        sleep=TIMEOUT_5SEC,
        func=get_csv_by_name,
        admin_client=admin_client,
        namespace=hco_namespace.name,
        csv_name=hco_target_version,
    )
    try:
        for csv in csv_sampler:
            if csv:
                return csv
    except TimeoutExpiredError:
        LOGGER.error(
            f"timeout waiting for target cluster service version: {hco_target_version}"
        )
        if py_config.get("data_collector"):
            data_collector_dict = get_data_collector_dict()
            collect_resources_yaml_instance(
                resources_to_collect=[ClusterServiceVersion],
                base_directory=data_collector_dict["data_collector_base_directory"],
            )
        raise


def wait_for_odf_update(target_version):
    def _get_updated_odf_csv(_target_version):
        csv_list = []
        for csv in cluster_resource(ClusterServiceVersion).get(
            namespace=NamespacesNames.OPENSHIFT_STORAGE
        ):
            if any(
                csv_name in csv.name
                for csv_name in [
                    "mcg-operator",
                    "ocs-operator",
                    "odf-csi-addons-operator",
                    "odf-operator",
                ]
            ):
                csv_instance = csv.instance
                phase = csv_instance.status.phase
                current_version = csv_instance.spec.version
                if (
                    phase != csv.Status.SUCCEEDED
                    or _target_version not in current_version
                ):
                    csv_list.append(
                        f"{csv.name} with status: {phase}, version: {csv_instance.spec.version}"
                    )
        return csv_list

    upgrade_sampler = TimeoutSampler(
        wait_timeout=TIMEOUT_20MIN,
        sleep=TIMEOUT_30SEC,
        func=_get_updated_odf_csv,
        _target_version=target_version,
    )

    for sample in upgrade_sampler:
        if not sample:
            return
        LOGGER.info(f"Following odf csvs are not updated: {','.join(sample)}")
