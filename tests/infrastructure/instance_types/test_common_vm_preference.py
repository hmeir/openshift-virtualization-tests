import pytest
from ocp_resources.template import Template
from ocp_resources.virtual_machine_cluster_preferences import (
    VirtualMachineClusterPreference,
)

from tests.infrastructure.instance_types.utils import assert_mismatch_vendor_label
from utilities.constants import VIRT_OPERATOR, Images
from utilities.virt import VirtualMachineForTests, running_vm

pytestmark = [pytest.mark.post_upgrade, pytest.mark.sno]


UNIQUE_PREFERENCE_LIST = [
    "alpine",
    "ubuntu",
    "cirros",
    "fedora",
    "linux",
    "linux.virtiotransitional",
    "legacy",
    "debian",
    "linux.efi",
    "oraclelinux",
]
CENTOS_PREFERENCE_LIST = ["centos.7", "centos.stream8", "centos.stream9"]
RHEL_PREFERENCE_LIST = ["rhel.7", "rhel.8", "rhel.9", "rhel.10"]
WINDOWS_PREFERENCE_LIST = [
    "windows.10",
    "windows.11",
    "windows.2k12",
    "windows.2k16",
    "windows.2k19",
    "windows.2k22",
    "windows.7",
    "windows.2k8",
]
NETWORK_PREFERENCE_LIST = [
    "centos.stream8.dpdk",
    "centos.stream9.dpdk",
    "rhel.8.dpdk",
    "rhel.9.dpdk",
]


def start_vm_with_cluster_preference(client, preference_name, namespace_name, cpu_sockets=None, cpu_cores=None):
    with VirtualMachineForTests(
        client=client,
        name=f"rhel-vm-with-{preference_name}",
        namespace=namespace_name,
        image=Images.Rhel.RHEL9_REGISTRY_GUEST_IMG,
        memory_requests=Images.Rhel.DEFAULT_MEMORY_SIZE,
        cpu_sockets=cpu_sockets,
        cpu_cores=cpu_cores,
        vm_preference=VirtualMachineClusterPreference(name=preference_name),
    ) as vm:
        running_vm(vm=vm, wait_for_interfaces=False, check_ssh_connectivity=False)


@pytest.fixture()
def vm_cluster_preferences_expected_list(windows_cluster_preferences_list, cluster_preferences_with_desktop_list):
    return (
        UNIQUE_PREFERENCE_LIST
        + NETWORK_PREFERENCE_LIST
        + cluster_preferences_with_desktop_list
        + windows_cluster_preferences_list
    )


@pytest.fixture()
def cluster_preferences_with_desktop_list(request):
    preference_names = request.param
    return preference_names + [
        f"{preference_name}.{Template.Workload.DESKTOP}"
        for preference_name in preference_names
        if preference_name != "rhel.10"
    ]


@pytest.fixture(scope="module")
def windows_cluster_preferences_list():
    windows_releases_list = WINDOWS_PREFERENCE_LIST
    return [
        *windows_releases_list,
        *[f"{preference_name}.virtio" for preference_name in windows_releases_list],
    ]


@pytest.mark.parametrize(
    "cluster_preferences_with_desktop_list",
    [
        pytest.param(
            RHEL_PREFERENCE_LIST + CENTOS_PREFERENCE_LIST,
            marks=pytest.mark.polarion("CNV-9981"),
        ),
    ],
    indirect=True,
)
def test_base_preferences_common_annotation(base_vm_cluster_preferences, vm_cluster_preferences_expected_list):
    base_cluster_preferences_names = [preference.name for preference in base_vm_cluster_preferences]
    assert set(base_cluster_preferences_names) == set(vm_cluster_preferences_expected_list), (
        "Not all base CNV cluster preferences exist\n existing cluster preferences:\n "
        f"{base_cluster_preferences_names} expected:\n {vm_cluster_preferences_expected_list}",
    )


@pytest.mark.gating
@pytest.mark.polarion("CNV-10798")
def test_common_preferences_vendor_labels(base_vm_cluster_preferences):
    assert_mismatch_vendor_label(resources_list=base_vm_cluster_preferences)


# all VMs use same image, we are testing the preferences so the image is irrelevant
@pytest.mark.tier3
class TestCommonVmPreference:
    @pytest.mark.polarion("CNV-9894")
    def test_common_vm_preference_windows(self, unprivileged_client, namespace, windows_cluster_preferences_list):
        for preference_name in windows_cluster_preferences_list:
            start_vm_with_cluster_preference(
                client=unprivileged_client,
                preference_name=preference_name,
                namespace_name=namespace.name,
                cpu_sockets=2,
            )

    @pytest.mark.parametrize(
        "cluster_preferences_with_desktop_list",
        [
            pytest.param(
                RHEL_PREFERENCE_LIST,
                marks=pytest.mark.polarion("CNV-9895"),
            ),
            pytest.param(
                CENTOS_PREFERENCE_LIST,
                marks=pytest.mark.polarion("CNV-9896"),
            ),
        ],
        indirect=True,
    )
    @pytest.mark.polarion("CNV-9895")
    def test_common_vm_preference_with_desktop(
        self, unprivileged_client, namespace, cluster_preferences_with_desktop_list
    ):
        for preference_name in cluster_preferences_with_desktop_list:
            start_vm_with_cluster_preference(
                client=unprivileged_client,
                preference_name=preference_name,
                namespace_name=namespace.name,
            )

    @pytest.mark.polarion("CNV-9897")
    def test_common_vm_preference_unique(self, unprivileged_client, namespace):
        for preference_name in UNIQUE_PREFERENCE_LIST:
            start_vm_with_cluster_preference(
                client=unprivileged_client,
                preference_name=preference_name,
                namespace_name=namespace.name,
            )

    @pytest.mark.polarion("CNV-10806")
    def test_common_vm_preference_dpdk(self, unprivileged_client, namespace):
        for preference_name in NETWORK_PREFERENCE_LIST:
            start_vm_with_cluster_preference(
                client=unprivileged_client,
                preference_name=preference_name,
                namespace_name=namespace.name,
                cpu_sockets=1,
                cpu_cores=1,
            )


@pytest.mark.post_upgrade
@pytest.mark.polarion("CNV-11289")
def test_common_preference_owner(base_vm_cluster_preferences):
    failed_preferences = []
    for vm_cluster_preference in base_vm_cluster_preferences:
        if (
            vm_cluster_preference.labels[f"{vm_cluster_preference.ApiGroup.APP_KUBERNETES_IO}/managed-by"]
            != VIRT_OPERATOR
        ):
            failed_preferences.append(vm_cluster_preference.name)
    assert not failed_preferences, f"The following preferences do no have {VIRT_OPERATOR} owner: {failed_preferences}"
