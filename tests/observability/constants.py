from utilities.constants import CRITICAL_STR, KUBEVIRT_STR

KUBEVIRT_HYPERCONVERGED_OPERATOR_HEALTH_STATUS = (
    "kubevirt_hyperconverged_operator_health_status"
)
NONE_STRING = "none"
WARNING_STR = "warning"
OPERATOR_HEALTH_IMPACT_VALUES = {
    CRITICAL_STR: "2",
    WARNING_STR: "1",
    NONE_STRING: "0",
}
KUBEVIRT_STR_LOWER = KUBEVIRT_STR.lower()
PENDING_STR = "pending"
SSP_DOWN = "SSPDown"
SSP_TEMPLATE_VALIDATOR_DOWN = "SSPTemplateValidatorDown"
SSP_FAILING_TO_RECONCILE = "SSPFailingToReconcile"
SSP_ALERTS_LIST = [
    SSP_DOWN,
    SSP_TEMPLATE_VALIDATOR_DOWN,
    SSP_FAILING_TO_RECONCILE,
]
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
