from ocp_resources.virtual_machine import VirtualMachine
from timeout_sampler import TimeoutExpiredError, TimeoutSampler

from utilities.constants import TIMEOUT_2MIN, TIMEOUT_5SEC


class MemoryDumpPhaseCompletedError(Exception):
    pass


class MemoryDumpPhaseRemovedError(Exception):
    pass


def wait_for_memory_dump_status_completed(vm):
    sampler = TimeoutSampler(
        wait_timeout=TIMEOUT_2MIN,
        sleep=TIMEOUT_5SEC,
        func=lambda: vm.instance.status.get("memoryDumpRequest", {}).get("phase"),
    )
    sample = None
    try:
        for sample in sampler:
            if sample == VirtualMachine.Status.COMPLETED:
                return
    except TimeoutExpiredError:
        raise MemoryDumpPhaseCompletedError(
            f"VM {vm.name} memoryDumpRequest.phase is {sample}"
        )


def wait_for_memory_dump_status_removed(vm):
    sampler = TimeoutSampler(
        wait_timeout=TIMEOUT_2MIN,
        sleep=TIMEOUT_5SEC,
        func=lambda: vm.instance.status.memoryDumpRequest,
    )
    sample = None
    try:
        for sample in sampler:
            if sample is None:
                return
    except TimeoutExpiredError:
        raise MemoryDumpPhaseRemovedError(
            f"VM {vm.name} status.memoryDumpRequest is {sample}"
        )
