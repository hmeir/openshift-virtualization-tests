import logging

import pytest
from kubernetes.dynamic.exceptions import ResourceNotFoundError
from ocp_resources.daemonset import DaemonSet
from ocp_resources.deployment import Deployment
from ocp_resources.resource import Resource

from utilities.constants import (
    HCO_OPERATOR,
    HCO_PART_OF_LABEL_VALUE,
    KUBEVIRT_HCO_NAME,
    MANAGED_BY_LABEL_VALUE_OLM,
    VIRT_API,
    VIRT_CONTROLLER,
    VIRT_HANDLER,
    VIRT_OPERATOR,
)

LOGGER = logging.getLogger(__name__)

APP_KUBERNETES_IO = Resource.ApiGroup.APP_KUBERNETES_IO
COMPONENT_LABLE = f"{APP_KUBERNETES_IO}/component"
VERSION_LABEL = f"{APP_KUBERNETES_IO}/version"
PART_OF_LABEL = f"{APP_KUBERNETES_IO}/part-of"
MANAGED_BY_LABEL = f"{APP_KUBERNETES_IO}/managed-by"


def filter_relevant_labels(labels_dict):
    relevant_labels_list = [
        COMPONENT_LABLE,
        VERSION_LABEL,
        PART_OF_LABEL,
        MANAGED_BY_LABEL,
    ]

    return {
        label: value
        for label, value in labels_dict.items()
        if label in relevant_labels_list
    }


def assert_custom_resource_labels(cr, expected_labels):
    cr_labels_dict = filter_relevant_labels(
        labels_dict=dict(cr.instance.metadata.labels)
    )
    assert (
        cr_labels_dict == expected_labels
    ), f"Labels mismatch!\nCurrent labels: {cr_labels_dict}\nExpected labels: {expected_labels}"


def assert_pods_labels(pods_list, expected_labels):
    for pod in pods_list:
        LOGGER.info(f"Verifying pod {pod.name} labels")
        pod_labels_dict = filter_relevant_labels(
            labels_dict=dict(pod.instance.metadata.labels)
        )
        assert (
            pod_labels_dict == expected_labels
        ), f"Labels mismatch!\nPod {pod.name} labels: {pod_labels_dict}\nExpected labels: {expected_labels}"


@pytest.fixture()
def virt_custom_resource(request, admin_client, hco_namespace):
    for resource in request.param["resource"].get(
        dyn_client=admin_client,
        name=request.param["name"],
        namespace=hco_namespace.name,
    ):
        return resource

    raise ResourceNotFoundError(
        f"No {request.param['name']} deployment/daemonset found"
    )


@pytest.fixture(scope="module")
def expected_labels_dicts(cnv_current_version):
    general_labels_dict = {
        f"{APP_KUBERNETES_IO}/component": "compute",
        f"{APP_KUBERNETES_IO}/version": cnv_current_version,
        f"{APP_KUBERNETES_IO}/part-of": HCO_PART_OF_LABEL_VALUE,
    }

    virt_api_labels_dict = {
        **general_labels_dict,
        MANAGED_BY_LABEL: VIRT_OPERATOR,
    }

    virt_controller_labels_dict = {
        **general_labels_dict,
        MANAGED_BY_LABEL: VIRT_OPERATOR,
    }

    virt_operator_labels_dict = {
        **general_labels_dict,
        MANAGED_BY_LABEL: MANAGED_BY_LABEL_VALUE_OLM,
    }

    virt_handler_labels_dict = {
        **general_labels_dict,
        MANAGED_BY_LABEL: VIRT_OPERATOR,
    }

    kubevirt_cr_labels_dict = {
        **general_labels_dict,
        MANAGED_BY_LABEL: HCO_OPERATOR,
    }

    return {
        VIRT_API: virt_api_labels_dict,
        VIRT_CONTROLLER: virt_controller_labels_dict,
        VIRT_OPERATOR: virt_operator_labels_dict,
        VIRT_HANDLER: virt_handler_labels_dict,
        KUBEVIRT_HCO_NAME: kubevirt_cr_labels_dict,
    }


@pytest.mark.parametrize(
    "virt_custom_resource, virt_pods",
    [
        pytest.param(
            {"resource": Deployment, "name": VIRT_API},
            VIRT_API,
            marks=pytest.mark.polarion("CNV-8017"),
            id=f"case: {VIRT_API}",
        ),
        pytest.param(
            {"resource": Deployment, "name": VIRT_CONTROLLER},
            VIRT_CONTROLLER,
            marks=pytest.mark.polarion("CNV-8019"),
            id=f"case: {VIRT_CONTROLLER}",
        ),
        pytest.param(
            {"resource": Deployment, "name": VIRT_OPERATOR},
            VIRT_OPERATOR,
            marks=pytest.mark.polarion("CNV-8021"),
            id=f"case: {VIRT_OPERATOR}",
        ),
        pytest.param(
            {"resource": DaemonSet, "name": VIRT_HANDLER},
            VIRT_HANDLER,
            marks=pytest.mark.polarion("CNV-8020"),
            id=f"case: {VIRT_HANDLER}",
        ),
    ],
    indirect=True,
)
def test_virt_resources_labels(virt_custom_resource, virt_pods, expected_labels_dicts):
    name = virt_custom_resource.name

    LOGGER.info(f"Verifying {name} deployment/daemonset labels")
    assert_custom_resource_labels(
        cr=virt_custom_resource, expected_labels=expected_labels_dicts[name]
    )

    LOGGER.info(f"Verifying {name} pods labels")
    assert_pods_labels(pods_list=virt_pods, expected_labels=expected_labels_dicts[name])


@pytest.mark.polarion("CNV-8084")
def test_kubevirt_cr_labels(kubevirt_resource_scope_session, expected_labels_dicts):
    name = kubevirt_resource_scope_session.name

    LOGGER.info(f"Verifying {name} labels")
    assert_custom_resource_labels(
        cr=kubevirt_resource_scope_session,
        expected_labels=expected_labels_dicts[name],
    )
