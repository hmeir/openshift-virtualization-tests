from utilities.constants import KUBEVIRT_STR

VIRT_ALERTS_LIST = [
    "VirtOperatorDown",
    "NoReadyVirtOperator",
    "LowVirtOperatorCount",
    "VirtAPIDown",
    "LowVirtOperatorCount",
    "VirtHandlerDaemonSetRolloutFailing",
    "LowReadyVirtOperatorsCount",
    "NoLeadingVirtOperator",
    "VirtOperatorRESTErrorsBurst",
    "VirtOperatorRESTErrorsHigh",
    "VirtApiRESTErrorsBurst",
    "VirtApiRESTErrorsHigh",
    "LowReadyVirtControllersCount",
    "NoReadyVirtController",
    "VirtControllerRESTErrorsHigh",
    "VirtControllerRESTErrorsBurst",
    "VirtHandlerRESTErrorsHigh",
    "VirtHandlerRESTErrorsBurst",
]
SSP_DOWN = "SSPDown"
SSP_TEMPLATE_VALIDATOR_DOWN = "SSPTemplateValidatorDown"
SSP_FAILING_TO_RECONCILE = "SSPFailingToReconcile"
SSP_ALERTS_LIST = [
    SSP_DOWN,
    SSP_TEMPLATE_VALIDATOR_DOWN,
    SSP_FAILING_TO_RECONCILE,
]
KUBEVIRT_HYPERCONVERGED_OPERATOR_HEALTH_STATUS = (
    "kubevirt_hyperconverged_operator_health_status"
)
KUBEVIRT_STR_LOWER = KUBEVIRT_STR.lower()
CONTAINERIZED_DATA_IMPORTER = "containerized-data-importer"
