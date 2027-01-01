import logging

from ocp_resources.pod import Pod
from ocp_resources.virtual_machine import VirtualMachine
from timeout_sampler import TimeoutExpiredError, TimeoutSampler

from tests.compute.virt.aaq.constants import POD_RESOURCES_SPEC
from utilities.constants import (
    POD_CONTAINER_SPEC,
    POD_SECURITY_CONTEXT_SPEC,
    SECURITY_CONTEXT,
    TIMEOUT_2MIN,
    TIMEOUT_5SEC,
)

LOGGER = logging.getLogger(__name__)


class PodForAAQTest(Pod):
    def __init__(
        self,
        name,
        namespace,
    ):
        super().__init__(name=name, namespace=namespace)

    def to_dict(self):
        super().to_dict()

        self.res.update({
            "spec": {
                SECURITY_CONTEXT: POD_SECURITY_CONTEXT_SPEC,
                "containers": [{**POD_CONTAINER_SPEC, **POD_RESOURCES_SPEC}],
            },
        })


def wait_when_pod_in_gated_state(pod):
    def _check_pod_in_gated_state(pod):
        if pod.status == Pod.Status.PENDING:
            pod_spec = pod.instance.spec
            return pod_spec.schedulingGates and any(
                gates["name"] == "ApplicationAwareQuotaGate" for gates in pod_spec.schedulingGates
            )

    LOGGER.info("Waiting for pod in schedulingGated state")
    samples = TimeoutSampler(
        wait_timeout=TIMEOUT_2MIN,
        sleep=TIMEOUT_5SEC,
        func=_check_pod_in_gated_state,
        pod=pod,
    )
    # POD created in schedulingGated state, check it was not switched to Running state in several seconds
    consecutive_check = 0
    try:
        for sample in samples:
            if sample:
                consecutive_check += 1
                if consecutive_check == 3:
                    return
            else:
                consecutive_check = 0
    except TimeoutExpiredError:
        LOGGER.error(f"The POD in {pod.status} state")
        raise


def restart_vm_wait_for_gated_state(vm):
    vmi_old_pod = vm.vmi.virt_launcher_pod
    vm.restart()
    vmi_old_pod.wait_deleted()
    vm.wait_for_specific_status(status=VirtualMachine.Status.STARTING)
    wait_when_pod_in_gated_state(pod=vm.vmi.virt_launcher_pod)


def check_arq_status_values(arq, expected_values):
    flatten_expected_values = flatten_dict(dictionary=expected_values)
    flatten_arq_status = flatten_dict(dictionary=arq.instance.status.used)
    failed_status_fields = {}
    for key, value in flatten_arq_status.items():
        if key in flatten_expected_values:
            if value != str(flatten_expected_values[key]):
                failed_status_fields[key] = f"current value: {value}, expected: {flatten_expected_values[key]}"
        else:
            if value != "0":
                failed_status_fields[key] = f"current value: {value}, expected: 0"
    assert not failed_status_fields, f"Incorrect fields in ARQ status: {failed_status_fields}"


# POD shows resources as: {'limits': {'cpu': '2'}}
# ARQ shows status as: {'limits.cpu': '2'}
# Need to flatten dicts to be able to compare values
def flatten_dict(dictionary, parent_key=""):
    items = []
    for key, value in dictionary.items():
        new_key = f"{parent_key}.{key}" if parent_key else key
        if isinstance(value, dict):
            items.extend(flatten_dict(value, new_key).items())
        else:
            items.append((new_key, value))
    return dict(items)
