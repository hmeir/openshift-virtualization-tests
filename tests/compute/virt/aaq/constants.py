AAQ_NAMESPACE_LABEL = {"application-aware-quota/enable-gating": ""}

QUOTA_HARD_SPEC = {
    "pods": "1",
    "limits.cpu": "2",
    "limits.memory": "2.5Gi",
    "requests.cpu": "1",
    "requests.memory": "1.2Gi",
    "requests.cpu/vmi": "2",
    "requests.memory/vmi": "2.5Gi",
    "requests.instances/vmi": "1",
}

POD_RESOURCES_SPEC = {
    "resources": {
        "limits": {
            "memory": "2Gi",
            "cpu": "2",
        },
        "requests": {
            "memory": "1Gi",
            "cpu": "1",
        },
    }
}

VM_CPU_CORES = 2
VM_MEMORY_GUEST = "2Gi"

EXPECTED_VMI_STATUS_VALUES = {
    "requests.instances/vmi": "1",
    "requests.cpu/vmi": VM_CPU_CORES,
    "requests.memory/vmi": VM_MEMORY_GUEST,
}
