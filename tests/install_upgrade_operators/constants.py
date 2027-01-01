from ocp_resources.resource import Resource

from utilities.constants import ENABLE_COMMON_BOOT_IMAGE_IMPORT, VERSION_LABEL_KEY

MANAGED_BY_LABEL_KEY = f"{Resource.ApiGroup.APP_KUBERNETES_IO}/managed-by"
COMPONENT_LABEL_KEY = f"{Resource.ApiGroup.APP_KUBERNETES_IO}/component"
PART_OF_LABEL_KEY = f"{Resource.ApiGroup.APP_KUBERNETES_IO}/part-of"
ALL_LABEL_KEYS = [
    MANAGED_BY_LABEL_KEY,
    VERSION_LABEL_KEY,
    COMPONENT_LABEL_KEY,
    PART_OF_LABEL_KEY,
]

SECTION_TITLE = "section_title"
FILE_SUFFIX = "file_suffix"
HCO_CR_CERT_CONFIG_CA_KEY = "ca"
HCO_CR_CERT_CONFIG_KEY = "certConfig"
HCO_CR_CERT_CONFIG_SERVER_KEY = "server"
HCO_CR_CERT_CONFIG_DURATION_KEY = "duration"
HCO_CR_CERT_CONFIG_RENEW_BEFORE_KEY = "renewBefore"
SIDECAR_FEATURE_GATE_KEY = "Sidecar"
WORKLOADUPDATEMETHODS = "workloadUpdateMethods"
KEY_PATH_SEPARATOR = "->"
TEMPLATE_VALIDATOR = "templateValidator"
DEVELOPER_CONFIGURATION = "developerConfiguration"
# featuregates:
DEPLOY_TEKTON_TASK = "deployTektonTaskResources"
DEPLOY_KUBE_SECONDARY_DNS = "deployKubeSecondaryDNS"
NON_ROOT = "nonRoot"
WITH_HOST_PASSTHROUGH_CPU = "withHostPassthroughCPU"
DISABLE_MDEV_CONFIGURATION = "disableMDevConfiguration"
PERSISTENT_RESERVATION = "persistentReservation"
FG_DISABLED = False
FG_ENABLED = True

FEATUREGATES = "featureGates"
RESOURCE_TYPE_STR = "resource_type"
RESOURCE_NAME_STR = "resource_name"
RESOURCE_NAMESPACE_STR = "resource_namespace"
KEY_NAME_STR = "key_name"
EXPECTED_KUBEVIRT_HARDCODED_FEATUREGATES = [
    "DataVolumes",
    "SRIOV",
    "CPUManager",
    "CPUNodeDiscovery",
    "Snapshot",
    "HotplugVolumes",
    "HotplugNICs",
    "ExpandDisks",
    "GPU",
    "HostDevices",
    "CommonInstancetypesDeploymentGate",
    "NUMA",
    "NetworkBindingPlugins",
    "WithHostModelCPU",
    "HypervStrictCheck",
    "VMExport",
    "KubevirtSeccompProfile",
    "DisableCustomSELinuxPolicy",
    "VMPersistentState",
    "VMLiveUpdateFeatures",
]
EXPECTED_CDI_HARDCODED_FEATUREGATES = [
    "DataVolumeClaimAdoption",
    "HonorWaitForFirstConsumer",
]
HCO_DEFAULT_FEATUREGATES = {
    DEPLOY_KUBE_SECONDARY_DNS: FG_DISABLED,
    DEPLOY_TEKTON_TASK: FG_DISABLED,
    DISABLE_MDEV_CONFIGURATION: FG_DISABLED,
    ENABLE_COMMON_BOOT_IMAGE_IMPORT: FG_ENABLED,
    PERSISTENT_RESERVATION: FG_DISABLED,
    NON_ROOT: FG_ENABLED,
    WITH_HOST_PASSTHROUGH_CPU: FG_DISABLED,
    "deployVmConsoleProxy": FG_DISABLED,
    "enableManagedTenantQuota": FG_DISABLED,
    "autoResourceLimits": FG_DISABLED,
    "alignCPUs": FG_DISABLED,
    "enableApplicationAwareQuota": FG_DISABLED,
    "downwardMetrics": FG_DISABLED,
}
CUSTOM_DATASOURCE_NAME = "custom-datasource"
WORKLOAD_UPDATE_STRATEGY_KEY_NAME = "workloadUpdateStrategy"

KONFLUX_IDMS_NAME = "zz-cnv-icsp-fallback"
KONFLUX_MIRROR_BASE_URL = "quay.io/openshift-virtualization/konflux-builds"
RH_IDMS_SOURCE = "registry.redhat.io/container-native-virtualization"
KONFLUX_PIPELINE = "Konflux"
BREW_MIRROR_BASE_URL = "brew.registry.redhat.io/container-native-virtualization"
