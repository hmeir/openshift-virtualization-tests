KUBEVIRT_VMI_CPU_USER_USAGE_SECONDS_TOTAL_QUERY_STR = (
    "kubevirt_vmi_cpu_user_usage_seconds_total"
)
KUBEVIRT_VMI_CPU_SYSTEM_USAGE_SECONDS_TOTAL_QUERY_STR = (
    "kubevirt_vmi_cpu_system_usage_seconds_total"
)
KUBEVIRT_VMI_CPU_USAGE_SECONDS_TOTAL_QUERY_STR = "kubevirt_vmi_cpu_usage_seconds_total"
CPU_USER = "cpu.user"
CPU_SYSTEM = "cpu.system"
CPU_TIME = "cpu.time"
TOTAL_10_ITERATIONS = 10
VIRSH_STR = "virsh"
PROMETHEUS_STR = "prometheus"
VIRSH_CPU_ELEMENTS = [CPU_TIME, CPU_USER, CPU_SYSTEM]

INSTANCE_TYPE_STR = "instance_type"
PREFERENCE_STR = "preference"
OTHER_STR = "<other>"
U1_MEDIUM_STR = "u1.medium"
RHEL9_STR = "rhel.9"
NONE_STR = "<none>"
OS_STR = "os"
FLAVOR_STR = "flavor"

INSTANCE_TYPE_LABELS = [INSTANCE_TYPE_STR, PREFERENCE_STR, FLAVOR_STR, OS_STR]
EXPECTED_CLUSTER_INSTANCE_TYPE_LABELS = {
    INSTANCE_TYPE_STR: U1_MEDIUM_STR,
    PREFERENCE_STR: RHEL9_STR,
    FLAVOR_STR: NONE_STR,
    OS_STR: NONE_STR,
}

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
