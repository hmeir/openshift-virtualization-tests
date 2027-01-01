import pytest
from ocp_resources.persistent_volume_claim import PersistentVolumeClaim
from ocp_utilities.infra import cluster_resource

from utilities.virt import (
    VirtualMachineForTests,
    fedora_vm_body,
    migrate_vm_and_verify,
    restart_vm_wait_for_running_vm,
    running_vm,
)

pytestmark = pytest.mark.usefixtures("skip_if_no_rwx_fs_storage")


@pytest.fixture(scope="class")
def persistent_efi_vm(
    namespace,
    unprivileged_client,
    cpu_for_migration,
):
    name = "fedora-persistent-efi-vm"
    with cluster_resource(VirtualMachineForTests)(
        namespace=namespace.name,
        name=name,
        client=unprivileged_client,
        body=fedora_vm_body(name=name),
        smm_enabled=True,
        efi_params={"persistent": True},
        cpu_model=cpu_for_migration,
    ) as vm:
        running_vm(vm=vm)
        yield vm


@pytest.fixture(scope="class")
def persistent_efi_pvc_is_bound(persistent_efi_vm):
    pvc = cluster_resource(PersistentVolumeClaim)(
        namespace=persistent_efi_vm.namespace,
        name=f"persistent-state-for-{persistent_efi_vm.name}",
    )
    assert pvc.bound(), "Persistent EFI PVC should be bound."
    return pvc


@pytest.fixture()
def migrated_persistent_efi_vm(persistent_efi_vm):
    migrate_vm_and_verify(vm=persistent_efi_vm, check_ssh_connectivity=True)
    return persistent_efi_vm


@pytest.mark.usefixtures(
    "persistent_tpm_storage_hco_config",
    "persistent_efi_vm",
)
class TestPersistentEFI:
    @pytest.mark.polarion("CNV-10541")
    def test_persistent_efi_vm_pvc_bound(self, persistent_efi_pvc_is_bound, hco_spec):
        efi_pvc_sc = persistent_efi_pvc_is_bound.instance.spec.storageClassName
        hco_vmstate_sc = hco_spec["vmStateStorageClass"]
        assert (
            efi_pvc_sc == hco_vmstate_sc
        ), f"Persistent EFI PVC Storage Class: {efi_pvc_sc} should be same with HCO configration: {hco_vmstate_sc}. "

    @pytest.mark.polarion("CNV-10542")
    def test_migrate_persistent_efi_vm(
        self,
        skip_when_one_node,
        skip_if_no_common_cpu,
        migrated_persistent_efi_vm,
    ):
        restart_vm_wait_for_running_vm(vm=migrated_persistent_efi_vm)
