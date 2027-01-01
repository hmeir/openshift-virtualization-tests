import logging

import pytest
from kubernetes.dynamic.exceptions import NotFoundError, ResourceNotFoundError
from ocp_resources.application_aware_resource_quota import ApplicationAwareResourceQuota
from ocp_resources.kubevirt import KubeVirt
from ocp_resources.pod import Pod
from ocp_resources.resource import ResourceEditor
from ocp_resources.virtual_machine import VirtualMachine
from timeout_sampler import TimeoutExpiredError, TimeoutSampler

from tests.compute.virt.aaq.constants import AAQ_NAMESPACE_LABEL, QUOTA_HARD_SPEC, VM_CPU_CORES, VM_MEMORY_GUEST
from tests.compute.virt.aaq.utils import PodForAAQTest, wait_when_pod_in_gated_state
from utilities.constants import TIMEOUT_5MIN, TIMEOUT_5SEC
from utilities.hco import ResourceEditorValidateHCOReconcile
from utilities.infra import get_pod_by_name_prefix, label_project
from utilities.virt import VirtualMachineForTests, fedora_vm_body, migrate_vm_and_verify, running_vm

LOGGER = logging.getLogger(__name__)


# AAQ - ApplicationAwareQuota, operator for managing resource quotas per component
@pytest.fixture(scope="module")
def enabled_aaq_feature_gate(admin_client, hco_namespace, hyperconverged_resource_scope_module):
    with ResourceEditorValidateHCOReconcile(
        patches={
            hyperconverged_resource_scope_module: {
                "spec": {
                    "featureGates": {"enableApplicationAwareQuota": True},
                }
            }
        },
        list_resource_reconcile=[KubeVirt],
        wait_for_reconcile_post_update=True,
    ):
        yield
    # need to wait when all AAQ system pods removed
    samples = TimeoutSampler(
        wait_timeout=TIMEOUT_5MIN,
        sleep=TIMEOUT_5SEC,
        func=get_pod_by_name_prefix,
        dyn_client=admin_client,
        pod_prefix="aaq-(controller|server)",
        namespace=hco_namespace.name,
        get_all=True,
    )
    sample = None
    try:
        for sample in samples:
            if not sample:
                break
    except TimeoutExpiredError:
        LOGGER.error(f"Some AAQ pods still present: {sample}")
        raise
    except (NotFoundError, ResourceNotFoundError):
        LOGGER.info("AAQ system PODs removed.")


@pytest.fixture(scope="module")
def updated_namespace_with_aaq_label(admin_client, namespace):
    label_project(name=namespace.name, label=AAQ_NAMESPACE_LABEL, admin_client=admin_client)


@pytest.fixture(scope="class")
def first_pod_for_aaq_test(namespace):
    with PodForAAQTest(
        name="first-pod-for-aaq-test",
        namespace=namespace.name,
    ) as pod:
        pod.wait_for_status(status=Pod.Status.RUNNING)
        yield pod


@pytest.fixture(scope="class")
def second_pod_for_aaq_test_in_gated_state(namespace):
    with PodForAAQTest(
        name="second-pod-for-aaq-test",
        namespace=namespace.name,
    ) as pod:
        wait_when_pod_in_gated_state(pod=pod)
        yield pod


@pytest.fixture(scope="class")
def first_vm_for_aaq_test(namespace, unprivileged_client, cpu_for_migration):
    vm_name = "first-vm-for-aaq-test"
    with VirtualMachineForTests(
        name=vm_name,
        namespace=namespace.name,
        cpu_cores=VM_CPU_CORES,
        memory_guest=VM_MEMORY_GUEST,
        body=fedora_vm_body(name=vm_name),
        client=unprivileged_client,
        cpu_model=cpu_for_migration,
    ) as vm:
        running_vm(vm=vm)
        yield vm


@pytest.fixture(scope="class")
def second_vm_for_aaq_test_in_gated_state(namespace, unprivileged_client):
    vm_name = "second-vm-for-aaq-test"
    with VirtualMachineForTests(
        name=vm_name,
        namespace=namespace.name,
        cpu_cores=VM_CPU_CORES,
        memory_guest=VM_MEMORY_GUEST,
        body=fedora_vm_body(name=vm_name),
        client=unprivileged_client,
        running=True,
    ) as vm:
        vm.wait_for_specific_status(status=VirtualMachine.Status.STARTING)
        wait_when_pod_in_gated_state(pod=vm.vmi.virt_launcher_pod)
        yield vm


# ARQ - ApplicationAwareResourceQuota, namespaced object containing quotas for resources
@pytest.fixture(scope="class")
def application_aware_resource_quota(namespace):
    with ApplicationAwareResourceQuota(
        name="application-aware-resource-quota-for-aaq-test",
        namespace=namespace.name,
        hard=QUOTA_HARD_SPEC,
    ) as arq:
        yield arq


@pytest.fixture()
def updated_arq_quota(request, namespace, application_aware_resource_quota):
    ResourceEditor({
        application_aware_resource_quota: {
            "spec": {
                "hard": request.param["hard"],
            }
        },
    }).update()


@pytest.fixture()
def migrated_arq_vm(first_vm_for_aaq_test):
    migrate_vm_and_verify(vm=first_vm_for_aaq_test)
