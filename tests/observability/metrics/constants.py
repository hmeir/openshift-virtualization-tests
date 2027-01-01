from utilities.constants import (
    FLAVOR_STR,
    INSTANCE_TYPE_STR,
    NONE_STR,
    OS_STR,
    PREFERENCE_STR,
)

KUBEVIRT_VMI_CPU_USER_USAGE_SECONDS_TOTAL_QUERY_STR = "kubevirt_vmi_cpu_user_usage_seconds_total"
KUBEVIRT_VMI_CPU_SYSTEM_USAGE_SECONDS_TOTAL_QUERY_STR = "kubevirt_vmi_cpu_system_usage_seconds_total"
KUBEVIRT_VMI_CPU_USAGE_SECONDS_TOTAL_QUERY_STR = "kubevirt_vmi_cpu_usage_seconds_total"
KUBEVIRT_CNAO_KUBEMACPOOL_DUPLICATE_MACS = "kubevirt_cnao_kubemacpool_duplicate_macs"
KUBEVIRT_CNAO_KUBEMACPOOL_MANAGER_UP = "kubevirt_cnao_kubemacpool_manager_up"
CPU_USER = "cpu.user"
CPU_SYSTEM = "cpu.system"
CPU_TIME = "cpu.time"
TOTAL_10_ITERATIONS = 10
VIRSH_STR = "virsh"
PROMETHEUS_STR = "prometheus"
VIRSH_CPU_ELEMENTS = [CPU_TIME, CPU_USER, CPU_SYSTEM]

OTHER_STR = "<other>"

INSTANCE_TYPE_LABELS = [INSTANCE_TYPE_STR, PREFERENCE_STR, FLAVOR_STR, OS_STR]

EXPECTED_NAMESPACE_INSTANCE_TYPE_LABELS = {
    INSTANCE_TYPE_STR: OTHER_STR,
    PREFERENCE_STR: OTHER_STR,
    FLAVOR_STR: NONE_STR,
    OS_STR: NONE_STR,
}
KUBEVIRT_VMI_PHASE_COUNT_STR = "kubevirt_vmi_phase_count"
KUBEVIRT_VMI_PHASE_COUNT = (
    f"{KUBEVIRT_VMI_PHASE_COUNT_STR}"
    "{{node='{node_name}', instance_type= '{instance_type}', preference='{preference}'}}"
)
KUBEVIRT_VMI_MEMORY_SWAP_OUT_TRAFFIC_BYTES = "kubevirt_vmi_memory_swap_out_traffic_bytes"
KUBEVIRT_VMI_MEMORY_DOMAIN_BYTE = "kubevirt_vmi_memory_domain_bytes"
KUBEVIRT_VMI_VCPU_WAIT_SECONDS_TOTAL = "kubevirt_vmi_vcpu_wait_seconds_total"
KUBEVIRT_VMI_MEMORY_SWAP_IN_TRAFFIC_BYTES = "kubevirt_vmi_memory_swap_in_traffic_bytes"
METRIC_SUM_QUERY = "sum({metric_name}{{instance_type='{instance_type_name}', preference='{preference}'}})"
KUBEVIRT_CONSOLE_ACTIVE_CONNECTIONS_BY_VMI = "kubevirt_console_active_connections{{vmi='{vm_name}'}}"
KUBEVIRT_VNC_ACTIVE_CONNECTIONS_BY_VMI = "kubevirt_vnc_active_connections{{vmi='{vm_name}'}}"

GO_VERSION_STR = "goversion"
KUBE_VERSION_STR = "kubeversion"
