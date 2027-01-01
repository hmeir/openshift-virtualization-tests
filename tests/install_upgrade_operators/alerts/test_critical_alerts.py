import pytest
from ocp_resources.endpoints import Endpoints
from ocp_resources.kubevirt import KubeVirt

from tests.install_upgrade_operators.alerts.utils import get_firing_alerts
from utilities.constants import KUBEVIRT_HCO_NAME, VIRT_OPERATOR


class TestCriticalAlerts:
    @pytest.mark.parametrize(
        "removed_cluster_role_binding,alert",
        [
            pytest.param(
                "kubevirt-controller",
                "VirtControllerRESTErrorsBurst",
                marks=(pytest.mark.polarion("CNV-8829")),
                id="Test_VirtControllerRESTErrorsBurst",
            ),
            pytest.param(
                "kubevirt-handler",
                "VirtHandlerRESTErrorsBurst",
                marks=(pytest.mark.polarion("CNV-8831")),
                id="Test_VirtHandlerRESTErrorsBurst",
            ),
            pytest.param(
                "kubevirt-apiserver",
                "VirtApiRESTErrorsBurst",
                marks=(pytest.mark.polarion("CNV-8832")),
                id="Test_VirtApiRESTErrorsBurst",
            ),
        ],
        indirect=["removed_cluster_role_binding"],
    )
    def test_rest_errors_burst(self, prometheus, removed_cluster_role_binding, alert):
        get_firing_alerts(prometheus=prometheus, alert_name=alert)


class TestVirtOperatorAlerts:
    @pytest.mark.parametrize(
        "annotated_resource, virt_alert_tested",
        [
            pytest.param(
                {
                    "annotations": {
                        "control-plane.alpha.kubernetes.io/leader": '{"holderIdentity":"fake-holder",'
                        '"leaseDurationSeconds":3600,"acquireTime":"now()",'
                        '"renewTime":"now()+1","leaderTransitions":1}'
                    },
                    "resource_type": Endpoints,
                    "name": VIRT_OPERATOR,
                },
                "NoLeadingVirtOperator",
                marks=(pytest.mark.polarion("CNV-8828")),
                id="Test_NoLeadingVirtOperator",
            )
        ],
        indirect=True,
    )
    def test_no_leading_virt_operator(
        self, prometheus, virt_alert_tested, annotated_resource
    ):
        get_firing_alerts(prometheus=prometheus, alert_name=virt_alert_tested)

    @pytest.mark.parametrize(
        "annotated_resource, virt_alert_tested",
        [
            pytest.param(
                {
                    "annotations": {
                        "a": "b",
                    },
                    "resource_type": KubeVirt,
                    "name": KUBEVIRT_HCO_NAME,
                },
                "VirtOperatorRESTErrorsBurst",
                marks=(pytest.mark.polarion("CNV-8830")),
                id="Test_VirtOperatorRESTErrorsBurst",
            ),
        ],
        indirect=True,
    )
    def test_virt_operator_rest_errors_burst(
        self,
        prometheus,
        virt_alert_tested,
        removed_kubevirt_operator_cluster_role_binding,
        annotated_resource,
    ):
        get_firing_alerts(prometheus=prometheus, alert_name=virt_alert_tested)
