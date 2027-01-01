import logging

import pytest
from ocp_resources.template import Template
from ocp_resources.virtual_machine_cluster_preferences import (
    VirtualMachineClusterPreference,
)
from ocp_utilities.infra import cluster_resource

from utilities.constants import Images
from utilities.virt import VirtualMachineForTests, running_vm

LOGGER = logging.getLogger(__name__)
pytestmark = [pytest.mark.post_upgrade, pytest.mark.sno]


UNIQUE_PREFERENCE_LIST = ["alpine", "cirros", "fedora", "ubuntu"]
CENTOS_PREFERENCE_LIST = ["centos.7", "centos.stream8", "centos.stream9"]
RHEL_PREFERENCE_LIST = ["rhel.7", "rhel.8", "rhel.9"]
WINDOWS_PREFERENCE_LIST = [
    "windows.10",
    "windows.11",
    "windows.2k12",
    "windows.2k16",
    "windows.2k19",
    "windows.2k22",
]


def start_vm_with_cluster_preference(client, preference_name, namespace_name):
    cluster_preference = cluster_resource(VirtualMachineClusterPreference)(
        name=preference_name
    )

    with cluster_resource(VirtualMachineForTests)(
        client=client,
        name=f"rhel-vm-with-{preference_name}",
        namespace=namespace_name,
        # TODO add corresponding images to the VM based on preference
        image=Images.Rhel.RHEL9_REGISTRY_GUEST_IMG,
        memory_guest=cluster_preference.instance.spec.requirements.memory.guest,
        cpu_sockets=cluster_preference.instance.spec.requirements.cpu.guest,
        vm_preference=cluster_preference,
    ) as vm:
        running_vm(vm=vm, wait_for_interfaces=False, check_ssh_connectivity=False)


@pytest.fixture()
def vm_cluster_preferences_expected_list(
    windows_cluster_preferences_list, cluster_preferences_with_desktop_list
):
    return (
        UNIQUE_PREFERENCE_LIST
        + cluster_preferences_with_desktop_list
        + windows_cluster_preferences_list
    )


@pytest.fixture()
def cluster_preferences_with_desktop_list(request):
    preference_names = request.param
    return preference_names + [
        f"{preference_name}.{Template.Workload.DESKTOP}"
        for preference_name in preference_names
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
def test_base_preferences_common_annotation(
    base_vm_cluster_preferences, vm_cluster_preferences_expected_list
):
    base_cluster_preferences_names = [
        preference.name for preference in base_vm_cluster_preferences
    ]
    assert set(base_cluster_preferences_names) == set(
        vm_cluster_preferences_expected_list
    ), (
        "Not all base CNV cluster preferences exist\n existing cluster preferences:\n "
        f"{base_cluster_preferences_names} expected:\n {vm_cluster_preferences_expected_list}",
    )


# all VMs use same image, we are testing the preferences so the image is irrelevant
@pytest.mark.tier3
class TestCommonVmPreference:
    @pytest.mark.polarion("CNV-9894")
    def test_common_vm_preference_windows(
        self, unprivileged_client, namespace, windows_cluster_preferences_list
    ):
        for preference_name in windows_cluster_preferences_list:
            start_vm_with_cluster_preference(
                client=unprivileged_client,
                preference_name=preference_name,
                namespace_name=namespace.name,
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
