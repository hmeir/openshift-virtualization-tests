# -*- coding: utf-8 -*-

"""
Import from HTTP server
"""

import logging

import pytest
from ocp_resources.datavolume import DataVolume
from ocp_resources.pod import Pod
from ocp_resources.resource import Resource
from ocp_resources.utils import TimeoutExpiredError, TimeoutSampler
from ocp_utilities.infra import cluster_resource
from openshift.dynamic.exceptions import UnprocessibleEntityError
from pytest_testconfig import config as py_config

from tests.os_params import FEDORA_LATEST
from tests.storage import utils
from tests.storage.constants import ALPINE_QCOW2_IMG
from tests.storage.utils import (
    assert_use_populator,
    get_importer_pod,
    wait_for_importer_container_message,
)
from utilities.constants import (
    OS_FLAVOR_RHEL,
    TIMEOUT_1MIN,
    TIMEOUT_3MIN,
    TIMEOUT_5MIN,
    TIMEOUT_12MIN,
    TIMEOUT_20SEC,
    TIMEOUT_30SEC,
    Images,
)
from utilities.infra import NON_EXIST_URL, get_http_image_url
from utilities.ssp import validate_os_info_vmi_vs_windows_os
from utilities.storage import (
    ErrorMsg,
    PodWithPVC,
    create_dummy_first_consumer_pod,
    create_dv,
    get_images_server_url,
    sc_volume_binding_mode_is_wffc,
)
from utilities.virt import running_vm

pytestmark = pytest.mark.post_upgrade


LOGGER = logging.getLogger(__name__)

ISO_IMG = "Core-current.iso"
TAR_IMG = "archive.tar"


def get_file_url(url, file_name):
    return f"{url}{file_name}"


def wait_for_pvc_recreate(pvc, pvc_original_timestamp):
    for sample in TimeoutSampler(
        wait_timeout=TIMEOUT_20SEC,
        sleep=1,
        func=lambda: pvc.instance.metadata.creationTimestamp != pvc_original_timestamp,
    ):
        if sample:
            break


@pytest.fixture()
def dv_with_annotation(skip_upstream, admin_client, namespace, linux_nad):
    with create_dv(
        dv_name="dv-annotation",
        namespace=namespace.name,
        url=f"{get_images_server_url()}{FEDORA_LATEST['image_path']}",
        storage_class=py_config["default_storage_class"],
        multus_annotation=linux_nad.name,
    ) as dv:
        dv.wait_for_status(
            status=DataVolume.Status.IMPORT_IN_PROGRESS,
            timeout=TIMEOUT_3MIN,
            stop_status=DataVolume.Status.SUCCEEDED,
        )
        importer_pod = get_importer_pod(dyn_client=admin_client, namespace=dv.namespace)
        return importer_pod.instance.metadata.annotations


@pytest.mark.sno
@pytest.mark.parametrize(
    "data_volume_multi_storage_scope_function",
    [
        pytest.param(
            {
                "dv_name": "import-http-dv",
                "source": "http",
                "image": ALPINE_QCOW2_IMG,
                "dv_size": "500Mi",
            },
            marks=pytest.mark.polarion("CNV-675"),
        ),
    ],
    indirect=True,
)
def test_delete_pvc_after_successful_import(
    data_volume_multi_storage_scope_function,
):
    pvc = data_volume_multi_storage_scope_function.pvc
    pvc_original_timestamp = pvc.instance.metadata.creationTimestamp
    pvc.delete()
    wait_for_pvc_recreate(pvc=pvc, pvc_original_timestamp=pvc_original_timestamp)
    storage_class = data_volume_multi_storage_scope_function.storage_class
    if sc_volume_binding_mode_is_wffc(sc=storage_class):
        create_dummy_first_consumer_pod(pvc=pvc)
    data_volume_multi_storage_scope_function.wait_for_dv_success()


@pytest.mark.sno
@pytest.mark.polarion("CNV-876")
def test_invalid_url(namespace, storage_class_matrix__module__):
    # negative flow - invalid url
    with create_dv(
        source="http",
        dv_name="import-http-dv-negative",
        namespace=namespace.name,
        url=NON_EXIST_URL,
        size="500Mi",
        storage_class=[*storage_class_matrix__module__][0],
    ) as dv:
        dv.wait_for_status(
            status=DataVolume.Status.IMPORT_IN_PROGRESS,
            timeout=TIMEOUT_5MIN,
            stop_status=DataVolume.Status.SUCCEEDED,
        )
        dv.wait_for_condition(
            condition=DataVolume.Condition.Type.READY,
            status=DataVolume.Condition.Status.FALSE,
            timeout=TIMEOUT_5MIN,
        )


@pytest.mark.sno
@pytest.mark.polarion("CNV-674")
def test_empty_url(namespace, storage_class_matrix__module__):
    with pytest.raises(UnprocessibleEntityError):
        with create_dv(
            source="http",
            dv_name="import-http-dv",
            namespace=namespace.name,
            url="",
            size="500Mi",
            storage_class=[*storage_class_matrix__module__][0],
        ):
            pass


@pytest.mark.sno
@pytest.mark.gating
@pytest.mark.parametrize(
    "file_name, image_id",
    [
        pytest.param(ISO_IMG, "iso", marks=(pytest.mark.polarion("CNV-377"))),
    ],
)
def test_successful_import_image(
    namespace,
    storage_class_matrix__module__,
    images_internal_http_server,
    file_name,
    image_id,
    cluster_csi_drivers_names,
):
    url = get_file_url(url=images_internal_http_server["http"], file_name=file_name)
    storage_class = [*storage_class_matrix__module__][0]
    with create_dv(
        source="http",
        dv_name=f"dv-{storage_class}-{image_id}",
        namespace=namespace.name,
        url=url,
        size=Images.Cirros.DEFAULT_DV_SIZE,
        storage_class=storage_class,
    ) as dv:
        dv.wait_for_dv_success()
        assert_use_populator(
            pvc=dv.pvc,
            storage_class=storage_class,
            cluster_csi_drivers_names=cluster_csi_drivers_names,
        )


@pytest.mark.sno
@pytest.mark.polarion("CNV-2338")
def test_successful_import_secure_archive(
    namespace,
    storage_class_matrix__module__,
    images_internal_http_server,
    internal_http_configmap,
    skip_block_volumemode_scope_module,
):
    """"Skip block volume mode - archive does not support block mode DVs,\
        https://github.com/kubevirt/containerized-data-importer/blob/master/doc/supported_operations.md"""

    url = get_file_url(url=images_internal_http_server["https"], file_name=TAR_IMG)
    with create_dv(
        source="http",
        dv_name="import-https-dv",
        namespace=namespace.name,
        url=url,
        cert_configmap=internal_http_configmap.name,
        content_type=DataVolume.ContentType.ARCHIVE,
        size="500Mi",
        storage_class=[*storage_class_matrix__module__][0],
    ) as dv:
        dv.wait_for_dv_success(timeout=TIMEOUT_5MIN)
        pvc = dv.pvc
        assert pvc.bound()
        with cluster_resource(PodWithPVC)(
            namespace=pvc.namespace,
            name=f"{pvc.name}-pod",
            pvc_name=pvc.name,
            volume_mode=dv.volume_mode,
        ) as pod:
            pod.wait_for_status(status=pod.Status.RUNNING)
            assert pod.execute(command=["ls", "-1", "/pvc"]).count("\n") == 3


@pytest.mark.sno
@pytest.mark.gating
@pytest.mark.polarion("CNV-2719")
def test_successful_import_secure_image(
    namespace,
    storage_class_matrix__module__,
    images_internal_http_server,
    internal_http_configmap,
):
    url = get_file_url(
        url=images_internal_http_server["https"],
        file_name=Images.Alpine.QCOW2_IMG_VERSIONED,
    )
    storage_class = [*storage_class_matrix__module__][0]
    with create_dv(
        source="http",
        dv_name="import-https-dv",
        namespace=namespace.name,
        url=url,
        cert_configmap=internal_http_configmap.name,
        size="500Mi",
        storage_class=storage_class,
    ) as dv:
        dv.wait_for_dv_success(timeout=TIMEOUT_5MIN)


@pytest.mark.sno
@pytest.mark.parametrize(
    ("content_type", "file_name"),
    [
        pytest.param(
            DataVolume.ContentType.KUBEVIRT,
            Images.Alpine.RAW_IMG_XZ,
            marks=(pytest.mark.polarion("CNV-784"), pytest.mark.smoke()),
        ),
    ],
    ids=["import_basic_auth_kubevirt"],
)
def test_successful_import_basic_auth(
    namespace,
    storage_class_matrix__module__,
    images_internal_http_server,
    internal_http_secret,
    content_type,
    file_name,
):
    with create_dv(
        source="http",
        dv_name="import-http-dv",
        namespace=namespace.name,
        url=get_file_url(
            url=images_internal_http_server["http_auth"], file_name=file_name
        ),
        content_type=content_type,
        size="500Mi",
        secret=internal_http_secret,
        storage_class=[*storage_class_matrix__module__][0],
    ) as dv:
        dv.wait_for_dv_success()


@pytest.mark.sno
@pytest.mark.polarion("CNV-2144")
def test_wrong_content_type(
    admin_client,
    namespace,
    storage_class_matrix__module__,
    images_internal_http_server,
):
    with create_dv(
        source="http",
        dv_name="import-http-dv",
        namespace=namespace.name,
        url=get_file_url(
            url=images_internal_http_server["http"],
            file_name=Images.Alpine.QCOW2_IMG_VERSIONED,
        ),
        content_type=DataVolume.ContentType.ARCHIVE,
        size="500Mi",
        storage_class=[*storage_class_matrix__module__][0],
    ) as dv:
        dv.wait_for_status(
            status=DataVolume.Status.IMPORT_IN_PROGRESS,
            timeout=TIMEOUT_1MIN,
            stop_status=DataVolume.Status.SUCCEEDED,
        )
        importer_pod = get_importer_pod(dyn_client=admin_client, namespace=dv.namespace)
        wait_for_importer_container_message(
            importer_pod=importer_pod, msg=ErrorMsg.EXIT_STATUS_2
        )


@pytest.mark.sno
@pytest.mark.parametrize(
    ("name", "https_config_map"),
    [
        pytest.param(
            "cnv-2812",
            {"data": "-----BEGIN CERTIFICATE-----"},
            marks=(pytest.mark.polarion("CNV-2812")),
        ),
        pytest.param(
            "cnv-2813", {"data": None}, marks=(pytest.mark.polarion("CNV-2813"))
        ),
    ],
    indirect=["https_config_map"],
)
def test_certconfigmap_incorrect_cert(
    admin_client,
    namespace,
    storage_class_matrix__module__,
    images_internal_http_server,
    name,
    https_config_map,
):
    with create_dv(
        source="http",
        dv_name=name,
        namespace=namespace.name,
        url=get_file_url(
            url=images_internal_http_server["https"],
            file_name=Images.Alpine.QCOW2_IMG_VERSIONED,
        ),
        cert_configmap=https_config_map.name,
        size="1Gi",
        storage_class=[*storage_class_matrix__module__][0],
    ) as dv:
        dv.wait_for_status(
            status=DataVolume.Status.IMPORT_IN_PROGRESS,
            timeout=TIMEOUT_1MIN,
            stop_status=DataVolume.Status.SUCCEEDED,
        )
        importer_pod = get_importer_pod(dyn_client=admin_client, namespace=dv.namespace)
        wait_for_importer_container_message(
            importer_pod=importer_pod,
            msg=ErrorMsg.CERTIFICATE_SIGNED_UNKNOWN_AUTHORITY,
        )


@pytest.mark.parametrize(
    "data_volume_multi_storage_scope_function",
    [
        pytest.param(
            {
                "dv_name": "cnv-2815",
                "source": "http",
                "image": ALPINE_QCOW2_IMG,
                "dv_size": "1Gi",
                "cert_configmap": "wrong_name",
                "wait": False,
            },
            marks=pytest.mark.polarion("CNV-2815"),
        ),
    ],
    indirect=True,
)
@pytest.mark.sno
@pytest.mark.polarion("CNV-2815")
def test_certconfigmap_missing_or_wrong_cm(data_volume_multi_storage_scope_function):
    with pytest.raises(TimeoutExpiredError):
        samples = TimeoutSampler(
            wait_timeout=TIMEOUT_1MIN,
            sleep=10,
            func=lambda: data_volume_multi_storage_scope_function.status
            != DataVolume.Status.IMPORT_SCHEDULED,
        )
        for sample in samples:
            if sample:
                LOGGER.error(
                    f"DV status is not as expected."
                    f"Expected: {DataVolume.Status.IMPORT_SCHEDULED}. "
                    f"Found: {data_volume_multi_storage_scope_function.status}"
                )


@pytest.mark.sno
@pytest.mark.parametrize(
    "number_of_processes",
    [
        pytest.param(
            4,
            marks=(pytest.mark.polarion("CNV-2001")),
        ),
    ],
)
def test_successful_concurrent_blank_disk_import(
    dv_list_created_by_multiprocess,
    vm_list_created_by_multiprocess,
):
    for vm in vm_list_created_by_multiprocess:
        running_vm(vm=vm)


@pytest.mark.parametrize(
    "data_volume_multi_storage_scope_function",
    [{"dv_name": "cnv-2004", "source": "blank", "image": "", "dv_size": "500Mi"}],
    indirect=True,
)
@pytest.mark.sno
@pytest.mark.polarion("CNV-2004")
def test_blank_disk_import_validate_status(data_volume_multi_storage_scope_function):
    data_volume_multi_storage_scope_function.wait_for_dv_success(timeout=TIMEOUT_5MIN)


@pytest.mark.destructive
@pytest.mark.parametrize(
    "data_volume_multi_storage_scope_function",
    [
        pytest.param(
            {
                "dv_name": "cnv-3362",
                "source": "http",
                "image": f"{Images.Rhel.DIR}/{Images.Rhel.RHEL8_2_IMG}",
                "dv_size": "25Gi",
                "access_modes": DataVolume.AccessMode.RWX,
                "wait": False,
            },
            marks=pytest.mark.polarion("CNV-3632"),
        ),
    ],
    indirect=True,
)
def test_vm_from_dv_on_different_node(
    admin_client,
    skip_when_one_node,
    skip_access_mode_rwo_scope_function,
    skip_non_shared_storage,
    schedulable_nodes,
    data_volume_multi_storage_scope_function,
):
    """
    Test that create and run VM from DataVolume (only use RWX access mode) on different node.
    It applies to shared storage like Ceph or NFS. It cannot be tested on local storage like HPP.
    """
    importer_pod = get_importer_pod(
        dyn_client=admin_client,
        namespace=data_volume_multi_storage_scope_function.namespace,
    )
    importer_node_name = importer_pod.node.name
    importer_pod.wait_for_status(status=Pod.Status.RUNNING, timeout=TIMEOUT_30SEC)
    nodes = list(
        filter(lambda node: importer_pod.node.name != node.name, schedulable_nodes)
    )
    data_volume_multi_storage_scope_function.wait_for_dv_success(timeout=TIMEOUT_12MIN)
    with utils.create_vm_from_dv(
        dv=data_volume_multi_storage_scope_function,
        vm_name=Images.Rhel.RHEL8_2_IMG,
        os_flavor=OS_FLAVOR_RHEL,
        node_selector=nodes[0].name,
        memory_requests=Images.Rhel.DEFAULT_MEMORY_SIZE,
    ) as vm_dv:
        assert vm_dv.vmi.node.name != importer_node_name


@pytest.mark.tier3
@pytest.mark.parametrize(
    "data_volume_multi_storage_scope_function,"
    "vm_instance_from_template_multi_storage_scope_function,"
    "started_windows_vm",
    [
        pytest.param(
            {
                "dv_name": "dv-win-19",
                "source": "http",
                "image": f"{Images.Windows.RAW_DIR}/{Images.Windows.WIN19_RAW}",
                "dv_size": Images.Windows.DEFAULT_DV_SIZE,
            },
            {
                "vm_name": f"vm-win-{py_config['latest_windows_os_dict']['os_version']}",
                "template_labels": py_config["latest_windows_os_dict"][
                    "template_labels"
                ],
                "ssh": True,
                "username": py_config["windows_username"],
                "password": py_config["windows_password"],
            },
            {"os_version": py_config["latest_windows_os_dict"]["os_version"]},
            marks=pytest.mark.polarion("CNV-3637"),
        ),
    ],
    indirect=True,
)
def test_successful_vm_from_imported_dv_windows(
    skip_upstream,
    unprivileged_client,
    namespace,
    data_volume_multi_storage_scope_function,
    vm_instance_from_template_multi_storage_scope_function,
    started_windows_vm,
):
    validate_os_info_vmi_vs_windows_os(
        vm=vm_instance_from_template_multi_storage_scope_function,
    )


@pytest.mark.sno
@pytest.mark.polarion("CNV-4724")
def test_dv_api_version_after_import(
    images_internal_http_server,
    namespace,
    storage_class_matrix__module__,
    unprivileged_client,
):
    with create_dv(
        dv_name="cnv-4724",
        namespace=namespace.name,
        url=get_http_image_url(
            image_directory=Images.Cirros.DIR, image_name=Images.Cirros.QCOW2_IMG
        ),
        size=Images.Cirros.DEFAULT_DV_SIZE,
        client=unprivileged_client,
        storage_class=[*storage_class_matrix__module__][0],
    ) as dv:
        assert dv.api_version == f"{dv.api_group}/{dv.ApiVersion.V1BETA1}"


@pytest.mark.polarion("CNV-5509")
def test_importer_pod_annotation(dv_with_annotation, linux_nad):
    # verify "k8s.v1.cni.cncf.io/networks" can pass to the importer pod
    assert (
        dv_with_annotation.get(f"{Resource.ApiGroup.K8S_V1_CNI_CNCF_IO}/networks")
        == linux_nad.name
    )
    assert '"interface": "net1"' in dv_with_annotation.get(
        f"{Resource.ApiGroup.K8S_V1_CNI_CNCF_IO}/network-status"
    )
