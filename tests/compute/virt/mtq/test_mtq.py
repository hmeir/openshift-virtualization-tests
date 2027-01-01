import logging

import pytest
from kubernetes.dynamic.exceptions import NotFoundError, ResourceNotFoundError
from ocp_resources.kubevirt import KubeVirt
from ocp_resources.limit_range import LimitRange
from ocp_resources.mtq import MTQ
from ocp_resources.resource_quota import ResourceQuota
from ocp_resources.virtual_machine_migration_resource_quota import (
    VirtualMachineMigrationResourceQuota,
)
from ocp_utilities.infra import cluster_resource

from utilities.hco import ResourceEditorValidateHCOReconcile
from utilities.infra import get_pod_by_name_prefix
from utilities.virt import (
    VirtualMachineForTests,
    fedora_vm_body,
    migrate_vm_and_verify,
    running_vm,
)

LOGGER = logging.getLogger(__name__)

pytestmark = pytest.mark.usefixtures("skip_when_one_node")


RQ_CPU = "1100m"
RQ_MEMORY = "2Gi"


def assert_resource_quota_values_not_changed(initial_value, after_migration_value):
    assert initial_value == after_migration_value, (
        "ResourceQuota values should be the same\n"
        f"Before migration: {initial_value}\n"
        f"After migration: {after_migration_value}"
    )


@pytest.fixture()
def limit_range_for_mtq_test(namespace):
    with cluster_resource(LimitRange)(
        name="limit-range-for-mtq-test",
        namespace=namespace.name,
        limits=[
            {
                "default": {"cpu": "1", "memory": "1.3Gi"},
                "defaultRequest": {"cpu": "100m", "memory": "1G"},
                "max": {"cpu": "1100m", "memory": "1.4Gi"},
                "type": "Container",
            }
        ],
    ) as limit_range:
        yield limit_range


@pytest.fixture(scope="class")
def resource_quota_for_mtq_test(namespace):
    with cluster_resource(ResourceQuota)(
        name="resource-quota-for-mtq-test",
        namespace=namespace.name,
        hard={
            "limits.cpu": RQ_CPU,
            "limits.memory": RQ_MEMORY,
            "requests.cpu": RQ_CPU,
            "requests.memory": RQ_MEMORY,
        },
    ) as resource_quota:
        yield resource_quota


@pytest.fixture(scope="class")
def vm_migration_resource_quota(namespace):
    with cluster_resource(VirtualMachineMigrationResourceQuota)(
        name="vmmrq-for-mtq-test",
        namespace=namespace.name,
        requests_cpu=RQ_CPU,
        requests_memory=RQ_MEMORY,
        limits_cpu=RQ_CPU,
        limits_memory=RQ_MEMORY,
    ) as vmmrq:
        yield vmmrq


@pytest.fixture()
def vm_for_mtq_test(request, namespace, unprivileged_client):
    with cluster_resource(VirtualMachineForTests)(
        name=request.param["name"],
        namespace=namespace.name,
        cpu_cores=request.param.get("cpu_cores"),
        cpu_requests=request.param.get("cpu_requests"),
        cpu_limits=request.param.get("cpu_limits"),
        memory_guest=request.param.get("memory_guest"),
        memory_requests=request.param.get("memory_requests"),
        memory_limits=request.param.get("memory_limits"),
        body=fedora_vm_body(name=request.param["name"]),
        client=unprivileged_client,
    ) as vm:
        running_vm(vm=vm)
        yield vm


@pytest.fixture()
def resource_quota_initial_values(resource_quota_for_mtq_test):
    return resource_quota_for_mtq_test.instance.spec.hard


@pytest.fixture()
def migrated_vm_with_mtq(vm_for_mtq_test):
    migrate_vm_and_verify(vm=vm_for_mtq_test)


@pytest.fixture(scope="class")
def enabled_mtq_feature_gate(
    admin_client, hco_namespace, hyperconverged_resource_scope_class
):
    with ResourceEditorValidateHCOReconcile(
        patches={
            hyperconverged_resource_scope_class: {
                "spec": {
                    "featureGates": {"enableManagedTenantQuota": True},
                }
            }
        },
        list_resource_reconcile=[KubeVirt, MTQ],
        wait_for_reconcile_post_update=True,
    ) as cr:
        yield
        # MTQ object is removed, so we should remove it from reconcile list
        cr.list_resource_reconcile = [KubeVirt]
    # need to wait when all mtq system pods removed
    try:
        for pod in get_pod_by_name_prefix(
            dyn_client=admin_client,
            pod_prefix="mtq-(controller|lock)",
            namespace=hco_namespace.name,
            get_all=True,
        ):
            pod.wait_deleted()
    except (NotFoundError, ResourceNotFoundError):
        LOGGER.info("MTQ system PODs already deleted.")


@pytest.fixture(scope="class")
def enabled_auto_resource_limits_feature_gate(hyperconverged_resource_scope_class):
    with ResourceEditorValidateHCOReconcile(
        patches={
            hyperconverged_resource_scope_class: {
                "spec": {
                    "featureGates": {"autoResourceLimits": True},
                }
            }
        },
        list_resource_reconcile=[KubeVirt],
        wait_for_reconcile_post_update=True,
    ):
        yield


@pytest.mark.usefixtures("enabled_mtq_feature_gate", "vm_migration_resource_quota")
class TestManagedTenantQuota:
    @pytest.mark.parametrize(
        "vm_for_mtq_test",
        [
            pytest.param(
                {
                    "name": "vm-with-requests-limits",
                    "cpu_requests": 1,
                    "cpu_limits": 1,
                    "memory_requests": "1.3Gi",
                    "memory_limits": "1.3Gi",
                },
                marks=pytest.mark.polarion("CNV-10623"),
                id="vm_with_requests_and_limits",
            ),
        ],
        indirect=True,
    )
    def test_migrate_vm_with_resource_quota(
        self,
        resource_quota_for_mtq_test,
        vm_for_mtq_test,
        resource_quota_initial_values,
        migrated_vm_with_mtq,
    ):
        assert_resource_quota_values_not_changed(
            initial_value=resource_quota_initial_values,
            after_migration_value=resource_quota_for_mtq_test.instance.spec.hard,
        )

    @pytest.mark.parametrize(
        "vm_for_mtq_test",
        [
            pytest.param(
                {
                    "name": "vm-with-guest-cpu-memory",
                    "cpu_cores": 1,
                    "memory_guest": "1Gi",
                },
                marks=pytest.mark.polarion("CNV-10624"),
                id="vm_with_guest_cpu_and_memory",
            ),
        ],
        indirect=True,
    )
    def test_migrate_vm_with_resource_quota_and_limit_range(
        self,
        resource_quota_for_mtq_test,
        limit_range_for_mtq_test,
        vm_for_mtq_test,
        resource_quota_initial_values,
        migrated_vm_with_mtq,
    ):
        assert_resource_quota_values_not_changed(
            initial_value=resource_quota_initial_values,
            after_migration_value=resource_quota_for_mtq_test.instance.spec.hard,
        )

    @pytest.mark.parametrize(
        "vm_for_mtq_test",
        [
            pytest.param(
                {
                    "name": "vm-with-guest-cpu-memory",
                    "cpu_cores": 1,
                    "memory_guest": "512Mi",
                    "cpu_limits": 1,  # TODO: remove cpu_limits when bug fixed, Jira: CNV-36957
                },
                marks=pytest.mark.polarion("CNV-10625"),
                id="vm_with_guest_cpu_memory_and_auto_limits",
            ),
        ],
        indirect=True,
    )
    def test_migrate_vm_with_resource_quota_and_auto_limits(
        self,
        resource_quota_for_mtq_test,
        enabled_auto_resource_limits_feature_gate,
        vm_for_mtq_test,
        resource_quota_initial_values,
        migrated_vm_with_mtq,
    ):
        assert_resource_quota_values_not_changed(
            initial_value=resource_quota_initial_values,
            after_migration_value=resource_quota_for_mtq_test.instance.spec.hard,
        )
