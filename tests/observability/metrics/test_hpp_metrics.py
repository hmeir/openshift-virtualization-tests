import pytest

from tests.observability.utils import validate_metrics_value
from utilities.constants import HOSTPATH_PROVISIONER_OPERATOR


@pytest.mark.parametrize(
    "scaled_deployment_scope_class",
    [{"deployment_name": HOSTPATH_PROVISIONER_OPERATOR, "replicas": 0}],
    indirect=["scaled_deployment_scope_class"],
)
@pytest.mark.usefixtures("disabled_virt_operator", "scaled_deployment_scope_class")
class TestHPPOperatorUpMetric:
    @pytest.mark.polarion("CNV-10435")
    def test_kubevirt_hpp_operator_up_metric(
        self,
        prometheus,
    ):
        validate_metrics_value(
            prometheus=prometheus,
            metric_name="kubevirt_hpp_operator_up",
            expected_value="0",
        )
