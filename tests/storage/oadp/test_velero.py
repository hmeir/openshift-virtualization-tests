import pytest

from utilities.virt import running_vm

pytestmark = pytest.mark.usefixtures("skip_if_no_storage_class_for_snapshot")


@pytest.mark.polarion("CNV-8695")
def test_restore_multiple_ns(
    imported_dv,
    rhel_vm_for_backup,
    restore_multiple_ns,
):
    pvc = imported_dv.pvc
    dv_status = imported_dv.status
    pvc_status = pvc.status
    assert (
        dv_status == imported_dv.Status.SUCCEEDED
    ), f"DV: {imported_dv.name} status is {dv_status}"
    assert pvc_status == pvc.Status.BOUND, f"PVC: {pvc.name} status is {pvc_status}"
    running_vm(vm=rhel_vm_for_backup)
