import logging
import shlex

from ocp_utilities.infra import cluster_resource
from pyhelper_utils.shell import run_ssh_commands

from tests.compute.virt.vm_cloning.constants import (
    ROOT_DISK_TEST_FILE_STR,
    SECOND_DISK_PATH,
    SECOND_DISK_TEST_FILE_STR,
)
from utilities.virt import VirtualMachineForTests, running_vm

LOGGER = logging.getLogger(__name__)


class VirtualMachineForCloning(VirtualMachineForTests):
    def __init__(
        self,
        vm_labels=None,
        vm_annotations=None,
        smbios_serial=None,
        **kwargs,
    ):
        super().__init__(
            generate_unique_name=False,
            **kwargs,
        )
        self.vm_labels = vm_labels
        self.vm_annotations = vm_annotations
        self.smbios_serial = smbios_serial

    def to_dict(self):
        super().to_dict()

        if self.vm_labels:
            self.res["metadata"].setdefault("labels", {}).update(self.vm_labels)

        if self.vm_annotations:
            self.res["metadata"].setdefault("annotations", {}).update(
                self.vm_annotations
            )

        if self.smbios_serial:
            self.res["spec"]["template"]["spec"].setdefault("domain", {}).setdefault(
                "firmware", {}
            ).update(
                {
                    "serial": self.smbios_serial,
                }
            )


def check_if_files_present_after_cloning(vm):
    LOGGER.info("Check if files present on the disks after cloning")
    run_ssh_commands(
        host=vm.ssh_exec,
        commands=[
            # check file on a root
            shlex.split(f"cat {ROOT_DISK_TEST_FILE_STR}"),
            # check on second disk
            shlex.split(f"sudo mount {SECOND_DISK_PATH} /mnt"),
            shlex.split(f"sudo cat {SECOND_DISK_TEST_FILE_STR}"),
        ],
    )


def assert_target_vm_has_new_pvc_disks(source_vm, target_vm):
    def _get_data_volumes_list(vm):
        return [
            volume["dataVolume"]["name"]
            for volume in vm.vmi.instance.spec.volumes
            if "dataVolume" in dict(volume)
        ]

    LOGGER.info("Checking that the target VM created new DataVolumes")
    source_vm_volumes_list = _get_data_volumes_list(vm=source_vm)
    target_vm_volumes_list = _get_data_volumes_list(vm=target_vm)

    assert set(source_vm_volumes_list) != set(target_vm_volumes_list), (
        f"DataVolume on VMs should be unique. \n "
        f"Source VM: {source_vm_volumes_list},\n "
        f"Target VM: {target_vm_volumes_list}"
    )


def get_target_vm_from_cloning_job(cloning_job):
    cloning_job_spec = cloning_job.instance.spec
    target_vm = cluster_resource(VirtualMachineForTests)(
        name=cloning_job_spec.target.name,
        namespace=cloning_job.namespace,
        os_flavor=cloning_job_spec.source.name.split("-")[0],
        generate_unique_name=False,
    )
    assert target_vm.exists, f"{target_vm.name} VM was not created."
    running_vm(vm=target_vm)

    yield target_vm
    target_vm.clean_up()
