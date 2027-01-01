"""
Common templates test Windows OS support
"""

import logging

import pytest

from tests.virt.cluster.common_templates.utils import (
    assert_vm_xml_efi,
    assert_windows_efi,
    check_machine_type,
    check_vm_xml_hyperv,
    check_windows_vm_hvinfo,
    validate_fs_info_virtctl_vs_windows_os,
    validate_libvirt_persistent_domain,
    validate_os_info_virtctl_vs_windows_os,
    validate_user_info_virtctl_vs_windows_os,
    validate_virtctl_guest_agent_data_over_time,
)
from tests.virt.cluster.utils import check_vm_xml_smbios
from tests.virt.utils import validate_pause_optional_migrate_unpause_windows_vm
from utilities.ssp import validate_os_info_vmi_vs_windows_os
from utilities.virt import migrate_vm_and_verify, running_vm

pytestmark = [pytest.mark.usefixtures("skip_on_psi_cluster", "persistent_storage_hco_config"), pytest.mark.post_upgrade]

LOGGER = logging.getLogger(__name__)
TESTS_CLASS_NAME = "TestCommonTemplatesWindows"


@pytest.fixture(scope="class")
def is_modern_windows(windows_os_matrix__class__):
    if [*windows_os_matrix__class__][0] not in ["win-10", "win-2016", "win-2019"]:
        return True
    return False


@pytest.fixture()
def skip_migration_if_modern_windows_and_no_rwx_fs_storage(is_modern_windows, rwx_fs_available_storage_classes_names):
    if is_modern_windows and not rwx_fs_available_storage_classes_names:
        pytest.skip("Modern Windows OS VM requires RWX+FS storage available on cluster for migration!")


@pytest.mark.parametrize(
    "golden_image_vm_object_from_template_multi_windows_os_multi_storage_scope_class",
    [
        ({
            "ssh": False,
        })
    ],
    indirect=True,
)
class TestCommonTemplatesWindows:
    @pytest.mark.sno
    @pytest.mark.dependency(name=f"{TESTS_CLASS_NAME}::create_vm")
    @pytest.mark.polarion("CNV-2196")
    def test_create_vm(
        self,
        cluster_modern_cpu_model_scope_class,
        unprivileged_client,
        namespace,
        windows_os_matrix__class__,
        golden_image_data_volume_multi_windows_os_multi_storage_scope_class,
        golden_image_vm_object_from_template_multi_windows_os_multi_storage_scope_class,
    ):
        """Test CNV VM creation from template"""

        LOGGER.info("Create VM from template.")
        golden_image_vm_object_from_template_multi_windows_os_multi_storage_scope_class.create(wait=True)

    @pytest.mark.sno
    @pytest.mark.dependency(name=f"{TESTS_CLASS_NAME}::start_vm", depends=[f"{TESTS_CLASS_NAME}::create_vm"])
    @pytest.mark.polarion("CNV-3785")
    def test_start_vm(
        self,
        windows_os_matrix__class__,
        golden_image_data_volume_multi_windows_os_multi_storage_scope_class,
        golden_image_vm_object_from_template_multi_windows_os_multi_storage_scope_class,
    ):
        """Test CNV common templates VM initiation"""

        running_vm(vm=golden_image_vm_object_from_template_multi_windows_os_multi_storage_scope_class)

    @pytest.mark.sno
    @pytest.mark.dependency(depends=[f"{TESTS_CLASS_NAME}::start_vm"])
    @pytest.mark.polarion("CNV-8854")
    def test_efi_secureboot_enabled_by_default(
        self,
        windows_os_matrix__class__,
        golden_image_data_volume_multi_windows_os_multi_storage_scope_class,
        golden_image_vm_object_from_template_multi_windows_os_multi_storage_scope_class,
    ):
        """Test CNV common templates EFI secureboot status"""

        vm = golden_image_vm_object_from_template_multi_windows_os_multi_storage_scope_class
        assert_vm_xml_efi(vm=vm)
        assert_windows_efi(vm=vm)

    @pytest.mark.sno
    @pytest.mark.dependency(depends=[f"{TESTS_CLASS_NAME}::start_vm"])
    @pytest.mark.polarion("CNV-3512")
    def test_vmi_guest_agent_info(
        self,
        golden_image_vm_object_from_template_multi_windows_os_multi_storage_scope_class,
    ):
        """Test Guest OS agent info."""
        validate_os_info_vmi_vs_windows_os(
            vm=golden_image_vm_object_from_template_multi_windows_os_multi_storage_scope_class,
        )

    @pytest.mark.sno
    @pytest.mark.dependency(depends=[f"{TESTS_CLASS_NAME}::start_vm"])
    @pytest.mark.polarion("CNV-4196")
    def test_virtctl_guest_agent_os_info(
        self,
        golden_image_vm_object_from_template_multi_windows_os_multi_storage_scope_class,
    ):
        validate_os_info_virtctl_vs_windows_os(
            vm=golden_image_vm_object_from_template_multi_windows_os_multi_storage_scope_class,
        )

    @pytest.mark.sno
    @pytest.mark.dependency(depends=[f"{TESTS_CLASS_NAME}::start_vm"])
    @pytest.mark.polarion("CNV-4197")
    def test_virtctl_guest_agent_fs_info(
        self,
        golden_image_vm_object_from_template_multi_windows_os_multi_storage_scope_class,
    ):
        validate_fs_info_virtctl_vs_windows_os(
            vm=golden_image_vm_object_from_template_multi_windows_os_multi_storage_scope_class,
        )

    @pytest.mark.sno
    @pytest.mark.dependency(depends=[f"{TESTS_CLASS_NAME}::start_vm"])
    @pytest.mark.polarion("CNV-4552")
    def test_virtctl_guest_agent_user_info(
        self,
        windows_os_matrix__class__,
        golden_image_vm_object_from_template_multi_windows_os_multi_storage_scope_class,
    ):
        validate_user_info_virtctl_vs_windows_os(
            vm=golden_image_vm_object_from_template_multi_windows_os_multi_storage_scope_class,
        )

    @pytest.mark.sno
    @pytest.mark.dependency(depends=[f"{TESTS_CLASS_NAME}::create_vm"])
    @pytest.mark.polarion("CNV-3303")
    def test_domain_label(
        self,
        unprivileged_client,
        namespace,
        windows_os_matrix__class__,
        golden_image_data_volume_multi_windows_os_multi_storage_scope_class,
        golden_image_vm_object_from_template_multi_windows_os_multi_storage_scope_class,
    ):
        """CNV common templates 'domain' label contains vm name"""
        vm = golden_image_vm_object_from_template_multi_windows_os_multi_storage_scope_class
        domain_label = vm.body["spec"]["template"]["metadata"]["labels"]["kubevirt.io/domain"]
        assert domain_label == vm.name, f"Wrong domain label: {domain_label}"

    @pytest.mark.sno
    @pytest.mark.dependency(depends=[f"{TESTS_CLASS_NAME}::start_vm"])
    @pytest.mark.polarion("CNV-2776")
    def test_hyperv(
        self,
        unprivileged_client,
        namespace,
        windows_os_matrix__class__,
        golden_image_data_volume_multi_windows_os_multi_storage_scope_class,
        golden_image_vm_object_from_template_multi_windows_os_multi_storage_scope_class,
    ):
        LOGGER.info("Verify VM HyperV values.")
        check_vm_xml_hyperv(vm=golden_image_vm_object_from_template_multi_windows_os_multi_storage_scope_class)

        check_windows_vm_hvinfo(
            vm=golden_image_vm_object_from_template_multi_windows_os_multi_storage_scope_class,
        )

    @pytest.mark.sno
    @pytest.mark.dependency(depends=[f"{TESTS_CLASS_NAME}::start_vm"])
    @pytest.mark.polarion("CNV-3674")
    def test_vm_machine_type(
        self,
        unprivileged_client,
        namespace,
        windows_os_matrix__class__,
        golden_image_data_volume_multi_windows_os_multi_storage_scope_class,
        golden_image_vm_object_from_template_multi_windows_os_multi_storage_scope_class,
    ):
        check_machine_type(vm=golden_image_vm_object_from_template_multi_windows_os_multi_storage_scope_class)

    @pytest.mark.sno
    @pytest.mark.dependency(depends=[f"{TESTS_CLASS_NAME}::start_vm"])
    @pytest.mark.polarion("CNV-3087")
    def test_pause_unpause_vm(
        self,
        unprivileged_client,
        namespace,
        windows_os_matrix__class__,
        golden_image_data_volume_multi_windows_os_multi_storage_scope_class,
        golden_image_vm_object_from_template_multi_windows_os_multi_storage_scope_class,
    ):
        """Test VM pause and unpause"""
        validate_pause_optional_migrate_unpause_windows_vm(
            vm=golden_image_vm_object_from_template_multi_windows_os_multi_storage_scope_class
        )

    @pytest.mark.sno
    @pytest.mark.dependency(depends=[f"{TESTS_CLASS_NAME}::start_vm"])
    @pytest.mark.polarion("CNV-4203")
    def test_vm_smbios_default(
        self,
        unprivileged_client,
        smbios_from_kubevirt_config,
        namespace,
        windows_os_matrix__class__,
        golden_image_data_volume_multi_windows_os_multi_storage_scope_class,
        golden_image_vm_object_from_template_multi_windows_os_multi_storage_scope_class,
    ):
        check_vm_xml_smbios(
            vm=golden_image_vm_object_from_template_multi_windows_os_multi_storage_scope_class,
            cm_values=smbios_from_kubevirt_config,
        )

    @pytest.mark.dependency(
        name=f"{TESTS_CLASS_NAME}::migrate_vm_and_verify",
        depends=[f"{TESTS_CLASS_NAME}::start_vm"],
    )
    @pytest.mark.polarion("CNV-3335")
    def test_migrate_vm(
        self,
        skip_migration_if_modern_windows_and_no_rwx_fs_storage,
        skip_if_no_common_modern_cpu,
        skip_access_mode_rwo_scope_class,
        unprivileged_client,
        namespace,
        windows_os_matrix__class__,
        golden_image_data_volume_multi_windows_os_multi_storage_scope_class,
        golden_image_vm_object_from_template_multi_windows_os_multi_storage_scope_class,
        regedit_process_in_windows_os,
    ):
        """Test SSH connectivity after migration"""
        migrate_vm_and_verify(
            vm=golden_image_vm_object_from_template_multi_windows_os_multi_storage_scope_class,
            check_ssh_connectivity=True,
        )
        validate_libvirt_persistent_domain(
            vm=golden_image_vm_object_from_template_multi_windows_os_multi_storage_scope_class
        )

    @pytest.mark.polarion("CNV-5903")
    @pytest.mark.dependency(depends=[f"{TESTS_CLASS_NAME}::migrate_vm_and_verify"])
    def test_pause_unpause_after_migrate(
        self,
        skip_access_mode_rwo_scope_class,
        unprivileged_client,
        namespace,
        windows_os_matrix__class__,
        golden_image_data_volume_multi_windows_os_multi_storage_scope_class,
        golden_image_vm_object_from_template_multi_windows_os_multi_storage_scope_class,
        regedit_process_in_windows_os,
    ):
        validate_pause_optional_migrate_unpause_windows_vm(
            vm=golden_image_vm_object_from_template_multi_windows_os_multi_storage_scope_class,
            pre_pause_pid=regedit_process_in_windows_os,
        )

    @pytest.mark.polarion("CNV-6009")
    @pytest.mark.dependency(depends=[f"{TESTS_CLASS_NAME}::migrate_vm_and_verify"])
    def test_verify_virtctl_guest_agent_data_after_migrate(
        self,
        skip_access_mode_rwo_scope_class,
        unprivileged_client,
        namespace,
        windows_os_matrix__class__,
        golden_image_data_volume_multi_windows_os_multi_storage_scope_class,
        golden_image_vm_object_from_template_multi_windows_os_multi_storage_scope_class,
    ):
        assert validate_virtctl_guest_agent_data_over_time(
            vm=golden_image_vm_object_from_template_multi_windows_os_multi_storage_scope_class
        ), "Guest agent stopped responding"

    @pytest.mark.sno
    @pytest.mark.dependency(depends=[f"{TESTS_CLASS_NAME}::create_vm"])
    @pytest.mark.polarion("CNV-3289")
    def test_vm_deletion(
        self,
        unprivileged_client,
        namespace,
        windows_os_matrix__class__,
        golden_image_data_volume_multi_windows_os_multi_storage_scope_class,
        golden_image_vm_object_from_template_multi_windows_os_multi_storage_scope_class,
    ):
        """Test CNV common templates VM deletion"""
        golden_image_vm_object_from_template_multi_windows_os_multi_storage_scope_class.delete(wait=True)
