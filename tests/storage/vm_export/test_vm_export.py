"""
VMExport tests
"""

import pytest
from kubernetes.client import ApiException
from ocp_resources.resource import Resource
from ocp_resources.virtual_machine_export import VirtualMachineExport
from pytest_testconfig import config as py_config

from tests.storage.vm_export.constants import VM_EXPORT_TEST_FILE_CONTENT, VM_EXPORT_TEST_FILE_NAME
from utilities.constants import QUARANTINED, Images
from utilities.storage import run_command_on_vm_and_check_output
from utilities.virt import running_vm

VIRTUALMACHINEEXPORTS = "virtualmachineexports"
ERROR_MSG_USER_CANNOT_CREATE_VM_EXPORT = (
    rf".*{VIRTUALMACHINEEXPORTS}.{Resource.ApiGroup.EXPORT_KUBEVIRT_IO} is forbidden: User.*cannot create resource"
    rf".*{VIRTUALMACHINEEXPORTS}.*in API group.*{Resource.ApiGroup.EXPORT_KUBEVIRT_IO}.*in the namespace"
)


@pytest.mark.parametrize(
    "namespace, data_volume_scope_function",
    [
        pytest.param(
            {"use_unprivileged_client": False},
            {
                "dv_name": "cirros-dv-9338",
                "image": f"{Images.Cirros.DIR}/{Images.Cirros.QCOW2_IMG}",
                "dv_size": Images.Cirros.DEFAULT_DV_SIZE,
                "storage_class": py_config["default_storage_class"],
            },
            marks=pytest.mark.polarion("CNV-9338"),
        )
    ],
    indirect=True,
)
def test_fail_to_vmexport_with_unprivileged_client_no_permissions(
    unprivileged_client,
    data_volume_scope_function,
):
    with pytest.raises(
        ApiException,
        match=ERROR_MSG_USER_CANNOT_CREATE_VM_EXPORT,
    ):
        with VirtualMachineExport(
            name="vmexport-unprivileged",
            namespace=data_volume_scope_function.namespace,
            client=unprivileged_client,
            source_api_group="",
            source_kind=VirtualMachineExport.SourceKind.PVC,
            source_name=data_volume_scope_function.name,
        ) as vmexport:
            assert not vmexport, "VMExport created by unprivileged client"


@pytest.mark.xfail(
    reason=f"{QUARANTINED}: Timeout exceeded during DataVolume import from VMExport. Tracked in CNV-80547",
    run=False,
)
@pytest.mark.polarion("CNV-9903")
@pytest.mark.gating()
def test_vmexport_snapshot_manifests(
    vm_from_vmexport,
):
    running_vm(vm=vm_from_vmexport)
    run_command_on_vm_and_check_output(
        vm=vm_from_vmexport, command=f"cat {VM_EXPORT_TEST_FILE_NAME}", expected_result=VM_EXPORT_TEST_FILE_CONTENT
    )
