import logging
import shlex

import bitmath
from ocp_resources.resource import ResourceEditor
from ocp_resources.secret import Secret
from ocp_resources.utils import TimeoutExpiredError, TimeoutSampler
from pyhelper_utils.shell import run_ssh_commands

from tests.compute.contants import DISK_SERIAL, REGEDIT_PROC_NAME, RHSM_SECRET_NAME
from tests.compute.virt.constants import VIRT_PROCESS_MEMORY_LIMITS
from utilities.constants import (
    RHSM_PASSWD,
    RHSM_USER,
    TCP_TIMEOUT_30SEC,
    TIMEOUT_1MIN,
    TIMEOUT_15SEC,
)
from utilities.infra import base64_encode_str, cluster_resource
from utilities.virt import (
    fetch_pid_from_linux_vm,
    migrate_vm_and_verify,
    prepare_cloud_init_user_data,
    restart_vm_wait_for_running_vm,
    start_and_fetch_processid_on_linux_vm,
    wait_for_running_vm,
    wait_for_ssh_connectivity,
)

LOGGER = logging.getLogger(__name__)
OS_PROC_NAME = {"linux": "ping", "windows": REGEDIT_PROC_NAME}


def get_linux_timezone(ssh_exec):
    return run_ssh_commands(
        host=ssh_exec, commands=shlex.split("timedatectl show | grep -i timezone")
    )[0]


def start_and_fetch_processid_on_windows_vm(vm, process_name):
    wait_for_ssh_connectivity(vm=vm)
    run_ssh_commands(
        host=vm.ssh_exec,
        commands=shlex.split(f"wmic process call create {process_name}"),
        tcp_timeout=TCP_TIMEOUT_30SEC,
    )
    return fetch_pid_from_windows_vm(vm=vm, process_name=process_name)


def fetch_pid_from_windows_vm(vm, process_name):
    cmd = shlex.split(
        rf"wmic process where (Name=\'{process_name}\') get processid /value"
    )
    cmd_res = run_ssh_commands(
        host=vm.ssh_exec, commands=cmd, tcp_timeout=TCP_TIMEOUT_30SEC
    )[0].strip()
    assert cmd_res, f"Process '{process_name}' not found in output: {cmd_res}"
    return int(cmd_res.split("=")[-1])


def validate_pause_optional_migrate_unpause_windows_vm(
    vm, pre_pause_pid=None, migrate=False
):
    proc_name = OS_PROC_NAME["windows"]
    if not pre_pause_pid:
        pre_pause_pid = start_and_fetch_processid_on_windows_vm(
            vm=vm, process_name=proc_name
        )
    pause_optional_migrate_unpause_and_check_connectivity(vm=vm, migrate=migrate)
    post_pause_pid = fetch_pid_from_windows_vm(vm=vm, process_name=proc_name)
    kill_processes_by_name_windows(vm=vm, process_name=proc_name)
    assert (
        post_pause_pid == pre_pause_pid
    ), f"PID mismatch!\nPre pause PID is: {pre_pause_pid}\nPost pause PID is: {post_pause_pid}"


def pause_optional_migrate_unpause_and_check_connectivity(vm, migrate=False):
    vm.vmi.pause(wait=True)
    if migrate:
        migrate_vm_and_verify(
            vm=vm, wait_for_interfaces=False, check_ssh_connectivity=False
        )
    vm.vmi.unpause(wait=True)
    LOGGER.info("Verify VM is running and ready after unpause")
    wait_for_running_vm(vm=vm)


def validate_pause_optional_migrate_unpause_linux_vm(
    vm, pre_pause_pid=None, migrate=False
):
    proc_name = OS_PROC_NAME["linux"]
    if not pre_pause_pid:
        pre_pause_pid = start_and_fetch_processid_on_linux_vm(
            vm=vm, process_name=proc_name, args="localhost"
        )
    pause_optional_migrate_unpause_and_check_connectivity(vm=vm, migrate=migrate)
    post_pause_pid = fetch_pid_from_linux_vm(vm=vm, process_name=proc_name)
    kill_processes_by_name_linux(vm=vm, process_name=proc_name)
    assert (
        post_pause_pid == pre_pause_pid
    ), f"PID mismatch!\nPre pause PID is: {pre_pause_pid}\nPost pause PID is: {post_pause_pid}"


def validate_libvirt_persistent_domain(vm):
    domain = vm.vmi.virt_launcher_pod.execute(
        command=shlex.split("virsh list --persistent"), container="compute"
    )
    assert vm.vmi.Status.RUNNING.lower() in domain


def kill_processes_by_name_linux(vm, process_name, check_rc=True):
    cmd = shlex.split(f"pkill {process_name}")
    run_ssh_commands(host=vm.ssh_exec, commands=cmd, check_rc=check_rc)


def kill_processes_by_name_windows(vm, process_name):
    cmd = shlex.split(f"taskkill /F /IM {process_name}")
    run_ssh_commands(host=vm.ssh_exec, commands=cmd, tcp_timeout=TCP_TIMEOUT_30SEC)


def verify_pods_priority_class_value(pods, expected_value):
    failed_pods_list = [
        pod.name
        for pod in pods
        if pod.instance.spec["priorityClassName"] != expected_value
    ]
    assert not failed_pods_list, (
        f"priorityClassName not set correctly in pods: {failed_pods_list}, "
        f"should be {expected_value}"
    )


def generate_rhsm_cloud_init_data():
    bootcmds = [
        f"mkdir /mnt/{RHSM_SECRET_NAME}",
        f'mount /dev/$(lsblk --nodeps -no name,serial | grep {DISK_SERIAL} | cut -f1 -d" ") /mnt/{RHSM_SECRET_NAME}',
        "subscription-manager config --rhsm.auto_enable_yum_plugins=0",
    ]

    return prepare_cloud_init_user_data(section="bootcmd", data=bootcmds)


def generate_rhsm_secret(namespace):
    with cluster_resource(Secret)(
        name=RHSM_SECRET_NAME,
        namespace=namespace.name,
        data_dict={
            "username": base64_encode_str(text=RHSM_USER),
            "password": base64_encode_str(text=RHSM_PASSWD),
        },
    ) as secret:
        yield secret


def register_vm_to_rhsm(vm):
    LOGGER.info("Register the VM with RedHat Subscription Manager")

    run_ssh_commands(
        host=vm.ssh_exec,
        commands=shlex.split(
            "sudo subscription-manager register "
            "--serverurl=subscription.rhsm.stage.redhat.com:443/subscription "
            "--baseurl=https://cdn.stage.redhat.com "
            f"--username=`sudo cat /mnt/{RHSM_SECRET_NAME}/username` "
            f"--password=`sudo cat /mnt/{RHSM_SECRET_NAME}/password` "
            "--auto-attach"
        ),
    )


def generate_attached_rhsm_secret_dict():
    return {
        "volume_name": "rhsm-secret-vol",
        "serial": DISK_SERIAL,
        "secret_name": RHSM_SECRET_NAME,
    }


def assert_vm_xml_efi(vm, secure_boot_enabled=True):
    LOGGER.info("Verify VM XML - EFI secureBoot values.")
    xml_dict_os = vm.vmi.xml_dict["domain"]["os"]
    ovmf_path = "/usr/share/OVMF"
    efi_path = f"{ovmf_path}/OVMF_CODE.secboot.fd"
    # efi vars path when secure boot is enabled: /usr/share/OVMF/OVMF_VARS.secboot.fd
    # efi vars path when secure boot is disabled: /usr/share/OVMF/OVMF_VARS.fd
    efi_vars_path = (
        f"{ovmf_path}/OVMF_VARS.{'secboot.' if secure_boot_enabled else ''}fd"
    )
    vmi_xml_efi_path = xml_dict_os["loader"]["#text"]
    vmi_xml_efi_vars_path = xml_dict_os["nvram"]["@template"]
    vmi_xml_os_secure = xml_dict_os["loader"]["@secure"]
    os_secure = "yes" if secure_boot_enabled else "no"
    assert (
        vmi_xml_efi_path == efi_path
    ), f"EFIPath value {vmi_xml_efi_path} does not match expected {efi_path} value"
    assert (
        vmi_xml_os_secure == os_secure
    ), f"EFI secure value {vmi_xml_os_secure} does not seem to be set as {os_secure}"
    assert (
        vmi_xml_efi_vars_path == efi_vars_path
    ), f"EFIVarsPath value {vmi_xml_efi_vars_path} does not match expected {efi_vars_path} value"


def assert_linux_efi(vm):
    """
    Verify guest OS is using EFI.
    """
    run_ssh_commands(host=vm.ssh_exec, commands=["ls", "-ld", "/sys/firmware/efi"])


def assert_windows_efi(vm):
    """
    Verify guest OS is using EFI.
    """
    out = run_ssh_commands(
        host=vm.ssh_exec,
        commands=shlex.split("bcdedit | findstr EFI"),
        tcp_timeout=TCP_TIMEOUT_30SEC,
    )[0]
    assert (
        "\\EFI\\Microsoft\\Boot\\bootmgfw.efi" in out
    ), f"EFI boot not found in path. bcdedit output:\n{out}"


def update_vm_efi_spec_and_restart(vm, spec=None, wait_for_interfaces=True):
    ResourceEditor(
        {
            vm: {
                "spec": {
                    "template": {
                        "spec": {
                            "domain": {"firmware": {"bootloader": {"efi": spec or {}}}}
                        }
                    }
                }
            }
        }
    ).update()
    restart_vm_wait_for_running_vm(vm=vm, wait_for_interfaces=wait_for_interfaces)


def get_virt_launcher_processes_memory_overuse(pod):
    memory_overuse = {}
    for process in VIRT_PROCESS_MEMORY_LIMITS.keys():
        memory_usage = bitmath.KiB(
            value=int(
                pod.execute(
                    command=shlex.split(
                        f"bash -c 'ps -o rss --no-headers -p $(pidof {process})'"
                    ),
                    container="compute",
                )
            )
        )
        if memory_usage > VIRT_PROCESS_MEMORY_LIMITS[process]:
            memory_overuse[process] = {
                "memory usage": memory_usage,
                "memory limit": VIRT_PROCESS_MEMORY_LIMITS[process],
            }
    return memory_overuse


def verify_wsl2_guest_works(vm):
    echo_string = "TEST"
    samples = TimeoutSampler(
        wait_timeout=TIMEOUT_1MIN,
        sleep=TIMEOUT_15SEC,
        func=run_ssh_commands,
        host=vm.ssh_exec,
        commands=shlex.split(f"wsl echo {echo_string}"),
    )
    try:
        for sample in samples:
            if sample and echo_string in sample[0]:
                return
    except TimeoutExpiredError:
        LOGGER.error(f"VM {vm.name} failed to start WSL2")
        raise
