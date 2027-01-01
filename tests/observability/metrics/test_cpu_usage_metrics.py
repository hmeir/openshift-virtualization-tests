import pytest

from tests.observability.metrics.constants import (
    CPU_SYSTEM,
    CPU_TIME,
    CPU_USER,
    PROMETHEUS_STR,
    VIRSH_CPU_ELEMENTS,
    VIRSH_STR,
)
from tests.observability.metrics.utils import (
    TOTAL_10_ITERATIONS,
    compare_virsh_and_prometheus_outputs_matching,
    get_prometheus_cpu_usage_dict,
    get_virsh_cpu_element_usage_dict,
)


@pytest.fixture(scope="class")
def virsh_prometheus_dict_cpu_usage(prometheus, running_metric_vm):
    virsh_prometheus_dict = {
        cpu_element: {VIRSH_STR: [], PROMETHEUS_STR: []}
        for cpu_element in VIRSH_CPU_ELEMENTS
    }
    for iteration in range(TOTAL_10_ITERATIONS):
        virsh_output_dict = get_virsh_cpu_element_usage_dict(vm=running_metric_vm)
        prometheus_output_dict = get_prometheus_cpu_usage_dict(prometheus=prometheus)
        for key in VIRSH_CPU_ELEMENTS:
            virsh_prometheus_dict[key][VIRSH_STR].append(virsh_output_dict[key])
            virsh_prometheus_dict[key][PROMETHEUS_STR].append(
                prometheus_output_dict[key]
            )
    return virsh_prometheus_dict


@pytest.fixture()
def virsh_prometheus_dict_cpu_list(virsh_prometheus_dict_cpu_usage, request):
    return virsh_prometheus_dict_cpu_usage[request.param]


@pytest.mark.usefixtures("virsh_prometheus_dict_cpu_usage")
class TestCpuUsageMetrics:
    @pytest.mark.parametrize(
        "virsh_prometheus_dict_cpu_list",
        [
            pytest.param(
                CPU_USER,
                marks=(pytest.mark.polarion("CNV-9742")),
            ),
            pytest.param(
                CPU_SYSTEM,
                marks=(pytest.mark.polarion("CNV-9740")),
            ),
            pytest.param(
                CPU_TIME,
                marks=(pytest.mark.polarion("CNV-9743")),
            ),
        ],
        indirect=True,
    )
    def test_verify_virsh_against_prometheus(self, virsh_prometheus_dict_cpu_list):
        compare_virsh_and_prometheus_outputs_matching(
            virsh_outputs_list=virsh_prometheus_dict_cpu_list[VIRSH_STR],
            prometheus_outputs_list=virsh_prometheus_dict_cpu_list[PROMETHEUS_STR],
        )
