import logging

import pytest
from kubernetes.client.rest import ApiException
from ocp_resources.datavolume import DataVolume
from ocp_utilities.infra import cluster_resource

import utilities.storage
from tests.storage import utils
from tests.storage.constants import REGISTRY_STR
from tests.storage.utils import (
    clean_up_multiprocess,
    create_vm_from_dv,
    get_importer_pod,
    wait_for_importer_container_message,
    wait_for_processes_exit_successfully,
)
from utilities.constants import (
    OS_FLAVOR_CIRROS,
    TIMEOUT_5MIN,
    TIMEOUT_10MIN,
    Images,
)
from utilities.exceptions import ProcessWithException
from utilities.ssp import wait_for_condition_message_value
from utilities.storage import ErrorMsg, check_disk_count_in_vm, create_dv
from utilities.virt import VirtualMachineForTests, running_vm

pytestmark = pytest.mark.post_upgrade


LOGGER = logging.getLogger(__name__)

QUAY_IMAGE = "docker://quay.io/kubevirt/cirros-registry-disk-demo"


@pytest.mark.sno
@pytest.mark.parametrize(
    ("dv_name", "url"),
    [
        pytest.param(
            "cnv-2198",
            "docker://quay.io/openshift-cnv/qe-cnv-tests-registry-official-cirros",
            marks=pytest.mark.polarion("CNV-2198"),
            id="image-registry-not-conform-registrydisk",
        ),
        pytest.param(
            "cnv-2340",
            "docker://quay.io/openshift-cnv/qe-cnv-tests-registry-fedora29-qcow2-rootdir",
            marks=pytest.mark.polarion("CNV-2340"),
            id="import-registry-fedora29-qcow-rootdir",
        ),
    ],
)
def test_disk_image_not_conform_to_registy_disk(
    admin_client, dv_name, url, namespace, storage_class_matrix__function__
):
    with utilities.storage.create_dv(
        source=REGISTRY_STR,
        dv_name=dv_name,
        namespace=namespace.name,
        url=url,
        storage_class=[*storage_class_matrix__function__][0],
    ) as dv:
        dv.wait_for_status(
            status=DataVolume.Status.IMPORT_IN_PROGRESS,
            timeout=TIMEOUT_5MIN,
            stop_status=DataVolume.Status.SUCCEEDED,
        )
        importer_pod = get_importer_pod(dyn_client=admin_client, namespace=dv.namespace)
        wait_for_importer_container_message(
            importer_pod=importer_pod,
            msg=ErrorMsg.DISK_IMAGE_IN_CONTAINER_NOT_FOUND,
        )


@pytest.mark.sno
@pytest.mark.polarion("CNV-2028")
def test_public_registry_multiple_data_volume(
    admin_client, namespace, storage_class_matrix__function__
):
    dvs = []
    vms = []
    dvs_processes = {}
    vms_processes = {}

    _storage_params = utils.storage_params(
        storage_class_matrix=storage_class_matrix__function__
    )
    try:
        for dv in ("dv1", "dv2", "dv3"):
            rdv = DataVolume(
                source=REGISTRY_STR,
                name=f"import-public-registry-quay-{dv}",
                namespace=namespace.name,
                url=QUAY_IMAGE,
                size="5Gi",
                content_type=DataVolume.ContentType.KUBEVIRT,
                privileged_client=admin_client,
                **_storage_params,
            )

            dv_process = ProcessWithException(target=rdv.create)
            dv_process.start()
            dvs_processes[dv] = dv_process
            dvs.append(rdv)

        wait_for_processes_exit_successfully(
            processes=dvs_processes, timeout=TIMEOUT_10MIN
        )

        for vm in [vm for vm in dvs]:
            rvm = cluster_resource(VirtualMachineForTests)(
                name=vm.name,
                namespace=namespace.name,
                os_flavor=OS_FLAVOR_CIRROS,
                data_volume=vm,
                memory_requests=Images.Cirros.DEFAULT_MEMORY_SIZE,
            )
            rvm.deploy()
            vms.append(rvm)

        for vm in vms:
            vm_process = ProcessWithException(target=vm.start)
            vm_process.start()
            vms_processes[vm.name] = vm_process

        wait_for_processes_exit_successfully(
            processes=vms_processes, timeout=TIMEOUT_5MIN
        )
        for vm in vms:
            running_vm(vm=vm, wait_for_interfaces=False)
            check_disk_count_in_vm(vm=vm)
    finally:
        clean_up_multiprocess(processes=vms_processes, object_list=vms)
        clean_up_multiprocess(processes=dvs_processes, object_list=dvs)


@pytest.mark.sno
@pytest.mark.parametrize(
    ("dv_name", "url", "cert_configmap", "content_type", "size"),
    [
        pytest.param(
            "import-public-registry-no-content-type-dv",
            QUAY_IMAGE,
            None,
            None,
            "5Gi",
            marks=(pytest.mark.polarion("CNV-2195")),
        ),
        pytest.param(
            "import-public-registry-empty-content-type-dv",
            QUAY_IMAGE,
            None,
            "",
            "5Gi",
            marks=(pytest.mark.polarion("CNV-2197"), pytest.mark.smoke()),
        ),
        pytest.param(
            "import-public-registry-quay-dv",
            QUAY_IMAGE,
            None,
            DataVolume.ContentType.KUBEVIRT,
            "5Gi",
            marks=(pytest.mark.polarion("CNV-2026")),
        ),
    ],
    ids=[
        "import-public-registry-no-content-type-dv",
        "import-public-registry-empty-content-type-dv",
        "import-public-registry-quay-dv",
    ],
)
def test_public_registry_data_volume(
    namespace,
    dv_name,
    url,
    cert_configmap,
    content_type,
    size,
    storage_class_matrix__function__,
):
    with utilities.storage.create_dv(
        source=REGISTRY_STR,
        dv_name=dv_name,
        namespace=namespace.name,
        url=url,
        cert_configmap=cert_configmap,
        content_type=content_type,
        size=size,
        storage_class=[*storage_class_matrix__function__][0],
    ) as dv:
        dv.wait_for_dv_success()
        with create_vm_from_dv(dv=dv) as vm_dv:
            check_disk_count_in_vm(vm=vm_dv)


# The following test is to show after imports fails because low capacity storage,
# we can overcome by updating to the right requested volume size and import successfully
@pytest.mark.sno
@pytest.mark.polarion("CNV-2024")
def test_public_registry_data_volume_low_capacity(
    namespace, storage_class_name_scope_function
):
    dv_param = {
        "dv_name": "import-public-registry-low-capacity-dv",
        "source": REGISTRY_STR,
        "url": QUAY_IMAGE,
        "storage_class": storage_class_name_scope_function,
    }
    # negative flow - low capacity volume
    with create_dv(
        source=dv_param["source"],
        dv_name=dv_param["dv_name"],
        namespace=namespace.name,
        url=dv_param["url"],
        content_type="",
        size="16Mi",
        storage_class=dv_param["storage_class"],
    ) as dv:
        dv.wait_for_status(
            status=DataVolume.Status.IMPORT_IN_PROGRESS,
            timeout=TIMEOUT_5MIN,
            stop_status=DataVolume.Status.SUCCEEDED,
        )
        wait_for_condition_message_value(
            resource=dv, expected_message=ErrorMsg.DATA_VOLUME_TOO_SMALL
        )
    # positive flow
    with create_dv(
        source=dv_param["source"],
        dv_name=dv_param["dv_name"],
        namespace=namespace.name,
        url=dv_param["url"],
        storage_class=dv_param["storage_class"],
    ) as dv:
        dv.wait_for_dv_success()
        with utils.create_vm_from_dv(dv=dv) as vm_dv:
            check_disk_count_in_vm(vm=vm_dv)


@pytest.mark.sno
@pytest.mark.polarion("CNV-2150")
def test_public_registry_data_volume_archive(
    namespace, storage_class_matrix__function__
):
    with pytest.raises(
        ApiException, match=r".*ContentType must be kubevirt when Source is Registry.*"
    ):
        with create_dv(
            source=REGISTRY_STR,
            dv_name="import-public-registry-archive",
            namespace=namespace.name,
            url=QUAY_IMAGE,
            content_type=DataVolume.ContentType.ARCHIVE,
            storage_class=[*storage_class_matrix__function__][0],
        ):
            return
