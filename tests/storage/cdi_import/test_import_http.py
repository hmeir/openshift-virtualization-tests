"""
Import from HTTP server
"""

import logging

import pytest
from kubernetes.dynamic.exceptions import UnprocessibleEntityError
from ocp_resources.datavolume import DataVolume
from ocp_resources.pod import Pod
from ocp_resources.resource import Resource
from ocp_resources.storage_profile import StorageProfile
from ocp_utilities.infra import cluster_resource
from pytest_testconfig import config as py_config
from timeout_sampler import TimeoutExpiredError, TimeoutSampler

from tests.os_params import FEDORA_LATEST
from tests.storage import utils
from tests.storage.constants import ALPINE_QCOW2_IMG, INTERNAL_HTTP_CONFIGMAP_NAME
from tests.storage.utils import (
    assert_disk_img,
    assert_num_files_in_pod,
    assert_use_populator,
    create_vm_and_verify_image_permission,
    get_file_url,
    get_importer_pod,
    wait_for_dv_non_succeeded_status,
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
from utilities.ssp import validate_os_info_vmi_vs_windows_os
from utilities.storage import (
    ErrorMsg,
    PodWithPVC,
    check_disk_count_in_vm,
    create_dummy_first_consumer_pod,
    create_dv,
    get_images_server_url,
    sc_volume_binding_mode_is_wffc,
)
from utilities.virt import running_vm

pytestmark = [
    pytest.mark.usefixtures("internal_http_configmap"),
    pytest.mark.post_upgrade,
]

LOGGER = logging.getLogger(__name__)

ISO_IMG = "Core-current.iso"
TAR_IMG = "archive.tar"
DEFAULT_DV_SIZE = Images.Alpine.DEFAULT_DV_SIZE

DV_PARAMS = {
    "file_name": Images.Alpine.QCOW2_IMG_VERSIONED,
    "source": "https",
    "content_type": DataVolume.ContentType.KUBEVIRT,
    "size": DEFAULT_DV_SIZE,
    "configmap_name": INTERNAL_HTTP_CONFIGMAP_NAME,
}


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
    wait_for_dv_non_succeeded_status(dv=data_volume_multi_storage_scope_function)

    data_volume_multi_storage_scope_function.wait_for_dv_success()
    with cluster_resource(PodWithPVC)(
        namespace=pvc.namespace,
        name=f"{data_volume_multi_storage_scope_function.name}-pod",
        pvc_name=data_volume_multi_storage_scope_function.name,
        volume_mode=StorageProfile(name=storage_class).instance.status[
            "claimPropertySets"
        ][0]["volumeMode"],
    ) as pod:
        pod.wait_for_status(status=pod.Status.RUNNING)
        assert_disk_img(pod=pod)


@pytest.mark.sno
@pytest.mark.polarion("CNV-876")
def test_invalid_url(dv_non_exist_url):
    dv_non_exist_url.wait_for_status(
        status=DataVolume.Status.IMPORT_IN_PROGRESS,
        timeout=TIMEOUT_5MIN,
        stop_status=DataVolume.Status.SUCCEEDED,
    )
    dv_non_exist_url.wait_for_condition(
        condition=DataVolume.Condition.Type.READY,
        status=DataVolume.Condition.Status.FALSE,
        timeout=TIMEOUT_5MIN,
    )


@pytest.mark.sno
@pytest.mark.polarion("CNV-674")
def test_empty_url(namespace, storage_class_name_scope_module):
    with pytest.raises(UnprocessibleEntityError):
        with create_dv(
            dv_name=f"cnv-674-{storage_class_name_scope_module}",
            namespace=namespace.name,
            url="",
            size=DEFAULT_DV_SIZE,
            storage_class=storage_class_name_scope_module,
        ):
            pass


@pytest.mark.parametrize(
    "dv_from_http_import",
    [
        pytest.param(
            {
                "dv_name": "cnv-2145",
                "file_name": TAR_IMG,
                "source": "http",
                "content_type": DataVolume.ContentType.ARCHIVE,
                "size": DEFAULT_DV_SIZE,
            },
        ),
    ],
    indirect=True,
)
@pytest.mark.sno
@pytest.mark.polarion("CNV-2145")
def test_successful_import_archive(
    skip_block_volumemode_scope_module,
    running_pod_with_dv_pvc,
):
    """"Skip block volume mode - archive does not support block mode DVs,\
       https://github.com/kubevirt/containerized-data-importer/blob/master/doc/supported_operations.md"""
    assert_num_files_in_pod(pod=running_pod_with_dv_pvc, expected_num_of_files=3)


@pytest.mark.sno
@pytest.mark.gating
@pytest.mark.parametrize(
    "dv_from_http_import",
    [
        pytest.param(
            {
                "dv_name": "cnv-2143",
                "file_name": Images.Alpine.QCOW2_IMG_VERSIONED,
                "source": "http",
                "content_type": DataVolume.ContentType.KUBEVIRT,
                "size": DEFAULT_DV_SIZE,
            },
            marks=pytest.mark.polarion("CNV-2143"),
        ),
        pytest.param(
            {
                "dv_name": "cnv-377",
                "file_name": ISO_IMG,
                "source": "http",
                "content_type": DataVolume.ContentType.KUBEVIRT,
                "size": DEFAULT_DV_SIZE,
            },
            marks=pytest.mark.polarion("CNV-377"),
        ),
    ],
    indirect=True,
)
def test_successful_import_image(
    running_pod_with_dv_pvc,
    dv_from_http_import,
    storage_class_name_scope_module,
    cluster_csi_drivers_names,
):
    assert_disk_img(pod=running_pod_with_dv_pvc)
    assert_use_populator(
        pvc=dv_from_http_import.pvc,
        storage_class=storage_class_name_scope_module,
        cluster_csi_drivers_names=cluster_csi_drivers_names,
    )


@pytest.mark.parametrize(
    "dv_from_http_import",
    [
        pytest.param(
            {
                "dv_name": "cnv-2338",
                "file_name": TAR_IMG,
                "source": "https",
                "content_type": DataVolume.ContentType.ARCHIVE,
                "size": DEFAULT_DV_SIZE,
                "configmap_name": INTERNAL_HTTP_CONFIGMAP_NAME,
            },
            marks=pytest.mark.polarion("CNV-2338"),
        ),
    ],
    indirect=True,
)
@pytest.mark.sno
def test_successful_import_secure_archive(
    skip_block_volumemode_scope_module, running_pod_with_dv_pvc
):
    """"Skip block volume mode - archive does not support block mode DVs,\
        https://github.com/kubevirt/containerized-data-importer/blob/master/doc/supported_operations.md"""
    assert_num_files_in_pod(pod=running_pod_with_dv_pvc, expected_num_of_files=3)


@pytest.mark.parametrize(
    "dv_from_http_import",
    [
        pytest.param(
            DV_PARAMS,
            marks=pytest.mark.polarion("CNV-2719"),
        ),
    ],
    indirect=True,
)
@pytest.mark.sno
@pytest.mark.gating
def test_successful_import_secure_image(running_pod_with_dv_pvc):
    assert_disk_img(pod=running_pod_with_dv_pvc)


@pytest.mark.sno
@pytest.mark.parametrize(
    ("content_type", "file_name"),
    [
        pytest.param(
            DataVolume.ContentType.ARCHIVE,
            TAR_IMG,
            marks=(pytest.mark.polarion("CNV-2339")),
        ),
        pytest.param(
            DataVolume.ContentType.KUBEVIRT,
            Images.Alpine.RAW_IMG_XZ,
            marks=(pytest.mark.polarion("CNV-784"), pytest.mark.smoke()),
        ),
    ],
    ids=["import_basic_auth_archive", "import_basic_auth_kubevirt"],
)
def test_successful_import_basic_auth(
    namespace,
    storage_class_matrix__module__,
    images_internal_http_server,
    internal_http_secret,
    content_type,
    file_name,
):
    storage_class = [*storage_class_matrix__module__][0]
    if (
        content_type == DataVolume.ContentType.ARCHIVE
        and storage_class_matrix__module__[storage_class]["volume_mode"] == "Block"
    ):
        pytest.skip("Skipping test, can't use archives with volumeMode block")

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
        storage_class=storage_class,
    ) as dv:
        dv.wait_for_dv_success()
        pvc = dv.pvc
        with cluster_resource(PodWithPVC)(
            namespace=pvc.namespace,
            name=f"{pvc.name}-pod",
            pvc_name=pvc.name,
            volume_mode=storage_class_matrix__module__[storage_class]["volume_mode"],
        ) as pod:
            pod.wait_for_status(status=pod.Status.RUNNING)


@pytest.mark.sno
@pytest.mark.parametrize(
    "dv_from_http_import",
    [
        pytest.param(
            {
                "dv_name": "cnv-2144",
                "file_name": Images.Alpine.QCOW2_IMG_VERSIONED,
                "source": "http",
                "content_type": DataVolume.ContentType.ARCHIVE,
                "size": DEFAULT_DV_SIZE,
            },
            marks=pytest.mark.polarion("CNV-2144"),
        ),
    ],
    indirect=True,
)
def test_wrong_content_type(
    admin_client,
    dv_from_http_import,
):
    dv_from_http_import.wait_for_status(
        status=DataVolume.Status.IMPORT_IN_PROGRESS,
        timeout=TIMEOUT_1MIN,
        stop_status=DataVolume.Status.SUCCEEDED,
    )
    importer_pod = get_importer_pod(
        dyn_client=admin_client, namespace=dv_from_http_import.namespace
    )
    wait_for_importer_container_message(
        importer_pod=importer_pod, msg=ErrorMsg.EXIT_STATUS_2
    )


@pytest.mark.parametrize(
    "dv_from_http_import",
    [
        pytest.param(
            DV_PARAMS,
            marks=pytest.mark.polarion("CNV-2811"),
        ),
    ],
    indirect=True,
)
@pytest.mark.sno
def test_certconfigmap(running_pod_with_dv_pvc):
    assert_num_files_in_pod(pod=running_pod_with_dv_pvc, expected_num_of_files=1)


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
    storage_class_name_scope_module,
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
        storage_class=storage_class_name_scope_module,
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
            1,
            marks=(pytest.mark.polarion("CNV-2151")),
        ),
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
        running_vm(vm=vm, wait_for_interfaces=False)
        check_disk_count_in_vm(vm=vm)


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


@pytest.mark.polarion("CNV-4032")
@pytest.mark.sno
def test_disk_image_after_import(
    skip_block_volumemode_scope_module, cirros_dv_unprivileged
):
    create_vm_and_verify_image_permission(dv=cirros_dv_unprivileged)


@pytest.mark.polarion("CNV-4724")
@pytest.mark.sno
def test_dv_api_version_after_import(cirros_dv_unprivileged):
    assert (
        cirros_dv_unprivileged.api_version
        == f"{cirros_dv_unprivileged.api_group}/{cirros_dv_unprivileged.ApiVersion.V1BETA1}"
    )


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
