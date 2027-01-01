import logging

import pytest
from ocp_resources.pod import Pod

from tests.compute.virt.aaq.constants import EXPECTED_VMI_STATUS_VALUES
from tests.compute.virt.aaq.utils import (
    check_arq_status_values,
    restart_vm_wait_for_gated_state,
)
from utilities.virt import migrate_vm_and_verify, wait_for_running_vm

LOGGER = logging.getLogger(__name__)

TESTS_POD_CLASS_NAME = "TestARQCanManagePods"
TESTS_VM_CLASS_NAME = "TestARQCanManageVMs"


pytestmark = [
    pytest.mark.usefixtures(
        "enabled_aaq_feature_gate",
        "updated_namespace_with_aaq_label",
    ),
    pytest.mark.gating,
]


@pytest.mark.usefixtures(
    "application_aware_resource_quota",
    "first_pod_for_aaq_test",
    "second_pod_for_aaq_test_in_gated_state",
)
class TestARQCanManagePods:
    @pytest.mark.dependency(name=f"{TESTS_POD_CLASS_NAME}::pod_gated")
    @pytest.mark.polarion("CNV-11234")
    def test_arq_pod_gated_when_quota_reached(
        self,
        application_aware_resource_quota,
        first_pod_for_aaq_test,
    ):
        check_arq_status_values(
            arq=application_aware_resource_quota,
            expected_values={
                **first_pod_for_aaq_test.instance.to_dict()["spec"]["containers"][0]["resources"],
                "pods": "1",
            },
        )

    @pytest.mark.parametrize(
        "updated_arq_quota",
        [
            pytest.param(
                {
                    "hard": {
                        "limits.cpu": "4",
                        "limits.memory": "5Gi",
                        "requests.cpu": "2",
                        "requests.memory": "2.5Gi",
                        "pods": "2",
                    },
                },
            ),
        ],
        indirect=True,
    )
    @pytest.mark.dependency(depends=[f"{TESTS_POD_CLASS_NAME}::pod_gated"])
    @pytest.mark.polarion("CNV-11281")
    def test_arq_gated_pod_started_when_quota_increased(
        self,
        second_pod_for_aaq_test_in_gated_state,
        updated_arq_quota,
    ):
        second_pod_for_aaq_test_in_gated_state.wait_for_status(status=Pod.Status.RUNNING)


@pytest.mark.usefixtures(
    "application_aware_resource_quota",
    "first_vm_for_aaq_test",
    "second_vm_for_aaq_test_in_gated_state",
)
class TestARQCanManageVMs:
    @pytest.mark.dependency(name=f"{TESTS_VM_CLASS_NAME}::vm_gated")
    @pytest.mark.polarion("CNV-11235")
    def test_arq_vm_gated_when_quota_reached(
        self,
        application_aware_resource_quota,
    ):
        check_arq_status_values(
            arq=application_aware_resource_quota,
            expected_values=EXPECTED_VMI_STATUS_VALUES,
        )

    @pytest.mark.dependency(depends=[f"{TESTS_VM_CLASS_NAME}::vm_gated"])
    @pytest.mark.polarion("CNV-11282")
    def test_arq_vm_migration_allowed_when_quota_reached(
        self,
        skip_when_one_node,
        skip_if_no_common_cpu,
        first_vm_for_aaq_test,
    ):
        migrate_vm_and_verify(vm=first_vm_for_aaq_test)

    @pytest.mark.parametrize(
        "updated_arq_quota",
        [
            pytest.param(
                {
                    "hard": {
                        "requests.cpu/vmi": "4",
                        "requests.memory/vmi": "5Gi",
                        "requests.instances/vmi": "2",
                    },
                },
            ),
        ],
        indirect=True,
    )
    @pytest.mark.dependency(depends=[f"{TESTS_VM_CLASS_NAME}::vm_gated"])
    @pytest.mark.polarion("CNV-11269")
    def test_arq_gated_vm_started_when_quota_increased(
        self,
        second_vm_for_aaq_test_in_gated_state,
        updated_arq_quota,
    ):
        wait_for_running_vm(vm=second_vm_for_aaq_test_in_gated_state)

    @pytest.mark.parametrize(
        "updated_arq_quota",
        [
            pytest.param(
                {
                    "hard": {
                        "requests.instances/vmi": "0",
                    },
                },
            ),
        ],
        indirect=True,
    )
    @pytest.mark.polarion("CNV-11236")
    def test_arq_vm_active_and_migratable_when_lower_quota_applied(
        self,
        skip_when_one_node,
        skip_if_no_common_cpu,
        first_vm_for_aaq_test,
        updated_arq_quota,
        migrated_arq_vm,
    ):
        restart_vm_wait_for_gated_state(vm=first_vm_for_aaq_test)
