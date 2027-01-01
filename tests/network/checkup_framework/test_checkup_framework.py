import pytest
from ocp_resources.resource import Resource

from tests.network.checkup_framework.constants import NONEXISTING_CONFIGMAP
from tests.network.checkup_framework.utils import (
    assert_failure_reason_in_configmap,
    assert_source_and_target_nodes,
    assert_successful_checkup,
    verify_failure_reason_in_log,
)


pytestmark = pytest.mark.usefixtures("framework_resources")

CNCF_IO_RESOURCE = Resource.ApiGroup.K8S_CNI_CNCF_IO
CONNECTIVITY_ISSUE_ERROR_REGEX_MESSAGE = (
    "run: failed to run check: failed due to connectivity issue: \\d+ packets "
    "transmitted, 0 packets received"
)
CONDITION_TIMEOUT_REGEX_MESSAGE = (
    r"setup: failed to wait for VMI 'test-checkup-framework/latency-check-target-.*' IP address to "
    "appear on status: timed out waiting for the condition"
)
LATENCY_NONEXISTENT_NAD_CONFIGMAP_ERROR_REGEX_MESSAGE = (
    rf"setup: network-attachment-definitions\.{CNCF_IO_RESOURCE} "
    '"non-existing-nad" not found'
)
LATENCY_NONEXISTENT_NAMESPACE_CONFIGMAP_ERROR_REGEX_MESSAGE = (
    f'test-checkup-framework-sa" cannot get resource "network-attachment-definitions" in API group "{CNCF_IO_RESOURCE}"'
    ' in the namespace "non-existing-namespace"'
)
LATENCY_ZERO_MILLISECONDS_CONFIGMAP_ERROR_REGEX_MESSAGE = (
    r'Kubevirt VM latency checkup failed: run : actual max latency "[0-9]+|(?:.[0-9]+)[^\W\d_]+" is greater than '
    'desired "0s"'
)
# Real error message example: 'actual max latency "577µs" is greater than desired'
LATENCY_NONEXISTENT_CONFIGMAP_ENV_JOB_ERROR_REGEX_MESSAGE = (
    f'configmaps "{NONEXISTING_CONFIGMAP}" not found'
)
LATENCY_NO_ENV_VARIABLES_JOB_ERROR_REGEX_MESSAGE = (
    'missing required environment variable: "CONFIGMAP_NAMESPACE"'
)


@pytest.mark.parametrize(
    "latency_configmap",
    [
        pytest.param(
            pytest.lazy_fixture("latency_disconnected_configmap"),
            marks=pytest.mark.polarion("CNV-8578"),
        ),
        pytest.param(
            pytest.lazy_fixture("latency_disconnected_configmap_sriov"),
            marks=pytest.mark.polarion("CNV-9535"),
        ),
    ],
)
def test_disconnected_network_job_failure(
    latency_configmap, latency_job, latency_job_failure
):
    assert_failure_reason_in_configmap(
        configmap=latency_configmap,
        expected_failure_message=CONNECTIVITY_ISSUE_ERROR_REGEX_MESSAGE,
    )


class TestCheckupLatencyLinuxBridgeNad:
    @pytest.mark.parametrize(
        "latency_configmap, expected_nodes_identical",
        [
            pytest.param(
                pytest.lazy_fixture("default_latency_configmap"),
                False,
                marks=pytest.mark.polarion("CNV-9404"),
            ),
            pytest.param(
                pytest.lazy_fixture("latency_same_node_configmap"),
                True,
                marks=pytest.mark.polarion("CNV-8581"),
            ),
        ],
    )
    def test_basic_configmap_linux_bridge_nad(
        self,
        checkup_ns,
        checkup_nad,
        latency_configmap,
        latency_job,
        expected_nodes_identical,
        latency_job_success,
    ):
        assert_source_and_target_nodes(
            configmap=latency_configmap,
            expected_nodes_identical=expected_nodes_identical,
        )

    @pytest.mark.polarion("CNV-9474")
    def test_two_configmaps_and_jobs_with_success_linux_bridge_nad(
        self,
        unprivileged_client,
        checkup_ns,
        checkup_nad,
        latency_two_configmaps,
        latency_two_jobs,
    ):
        for index in range(len(latency_two_jobs)):
            assert_successful_checkup(
                unprivileged_client=unprivileged_client,
                configmap=latency_two_configmaps[index],
                job=latency_two_jobs[index],
                checkup_ns=checkup_ns,
            )

    @pytest.mark.parametrize(
        "latency_configmap",
        [
            pytest.param(
                pytest.lazy_fixture("default_latency_configmap"),
                marks=pytest.mark.polarion("CNV-8453"),
            ),
        ],
    )
    def test_concurrent_checkup_jobs_linux_bridge_nad(
        self,
        unprivileged_client,
        checkup_ns,
        checkup_nad,
        latency_configmap,
        latency_job,
        latency_concurrent_job,
        latency_concurrent_job_failure,
    ):
        # Make sure the second, concurrent, job failed due to the configMap being already in use:
        verify_failure_reason_in_log(
            unprivileged_client=unprivileged_client,
            job=latency_concurrent_job,
            checkup_ns=checkup_ns,
            failure_message_regex="configMap is already in use",
        )

    @pytest.mark.parametrize(
        "latency_job, failure_message_regex",
        [
            pytest.param(
                pytest.lazy_fixture("latency_nonexistent_configmap_env_job"),
                LATENCY_NONEXISTENT_CONFIGMAP_ENV_JOB_ERROR_REGEX_MESSAGE,
                marks=pytest.mark.polarion("CNV-8535"),
            ),
            pytest.param(
                pytest.lazy_fixture("latency_no_env_variables_job"),
                LATENCY_NO_ENV_VARIABLES_JOB_ERROR_REGEX_MESSAGE,
                marks=pytest.mark.polarion("CNV-9482"),
            ),
        ],
    )
    def test_job_failure_linux_bridge_nad(
        self,
        unprivileged_client,
        checkup_ns,
        checkup_nad,
        default_latency_configmap,
        latency_job,
        failure_message_regex,
        latency_job_failure,
    ):
        verify_failure_reason_in_log(
            unprivileged_client=unprivileged_client,
            job=latency_job,
            checkup_ns=checkup_ns,
            failure_message_regex=failure_message_regex,
        )

    @pytest.mark.parametrize(
        "latency_configmap, failure_message_regex",
        [
            pytest.param(
                pytest.lazy_fixture("latency_nonexistent_nad_configmap"),
                LATENCY_NONEXISTENT_NAD_CONFIGMAP_ERROR_REGEX_MESSAGE,
                marks=pytest.mark.polarion("CNV-9479"),
            ),
            pytest.param(
                pytest.lazy_fixture("latency_nonexistent_namespace_configmap"),
                LATENCY_NONEXISTENT_NAMESPACE_CONFIGMAP_ERROR_REGEX_MESSAGE,
                marks=pytest.mark.polarion("CNV-9481"),
            ),
            pytest.param(
                pytest.lazy_fixture("latency_one_second_timeout_configmap"),
                CONDITION_TIMEOUT_REGEX_MESSAGE,
                marks=pytest.mark.polarion("CNV-8656"),
            ),
            pytest.param(
                pytest.lazy_fixture("latency_zero_milliseconds_configmap"),
                LATENCY_ZERO_MILLISECONDS_CONFIGMAP_ERROR_REGEX_MESSAGE,
                marks=pytest.mark.polarion("CNV-9475"),
            ),
            pytest.param(
                pytest.lazy_fixture("latency_nonexistent_node_configmap"),
                CONDITION_TIMEOUT_REGEX_MESSAGE,
                marks=pytest.mark.polarion("CNV-9476"),
            ),
        ],
    )
    def test_configmap_error_job_failure_linux_bridge_nad(
        self,
        unprivileged_client,
        checkup_ns,
        checkup_nad,
        latency_configmap,
        latency_job,
        failure_message_regex,
        latency_job_failure,
    ):
        verify_failure_reason_in_log(
            unprivileged_client=unprivileged_client,
            job=latency_job,
            checkup_ns=checkup_ns,
            failure_message_regex=failure_message_regex,
        )


class TestCheckupLatencySriovNetwork:
    @pytest.mark.parametrize(
        "latency_configmap, expected_nodes_identical",
        [
            pytest.param(
                pytest.lazy_fixture("default_latency_configmap"),
                False,
                marks=pytest.mark.polarion("CNV-10418"),
            ),
            pytest.param(
                pytest.lazy_fixture("latency_same_node_configmap"),
                True,
                marks=pytest.mark.polarion("CNV-10419"),
            ),
        ],
    )
    def test_basic_configmap_sriov_network(
        self,
        skip_when_no_sriov,
        checkup_ns,
        checkup_sriov_network,
        latency_configmap,
        latency_job,
        expected_nodes_identical,
        latency_job_success,
    ):
        assert_source_and_target_nodes(
            configmap=latency_configmap,
            expected_nodes_identical=expected_nodes_identical,
        )

    @pytest.mark.polarion("CNV-10420")
    def test_two_configmaps_and_jobs_with_success_sriov_network(
        self,
        skip_when_no_sriov,
        unprivileged_client,
        checkup_sriov_network,
        checkup_ns,
        latency_two_configmaps,
        latency_two_jobs,
    ):
        for index in range(len(latency_two_jobs)):
            assert_successful_checkup(
                unprivileged_client=unprivileged_client,
                configmap=latency_two_configmaps[index],
                job=latency_two_jobs[index],
                checkup_ns=checkup_ns,
            )

    @pytest.mark.parametrize(
        "latency_configmap",
        [
            pytest.param(
                pytest.lazy_fixture("default_latency_configmap"),
                marks=pytest.mark.polarion("CNV-10421"),
            ),
        ],
    )
    def test_concurrent_checkup_jobs_sriov_network(
        self,
        skip_when_no_sriov,
        unprivileged_client,
        checkup_ns,
        checkup_sriov_network,
        latency_configmap,
        latency_job,
        latency_concurrent_job,
        latency_concurrent_job_failure,
    ):
        # Make sure the second, concurrent, job failed due to the configMap being already in use:
        verify_failure_reason_in_log(
            unprivileged_client=unprivileged_client,
            job=latency_concurrent_job,
            checkup_ns=checkup_ns,
            failure_message_regex="configMap is already in use",
        )

    @pytest.mark.parametrize(
        "latency_job, failure_message_regex",
        [
            pytest.param(
                pytest.lazy_fixture("latency_nonexistent_configmap_env_job"),
                LATENCY_NONEXISTENT_CONFIGMAP_ENV_JOB_ERROR_REGEX_MESSAGE,
                marks=pytest.mark.polarion("CNV-10422"),
            ),
            pytest.param(
                pytest.lazy_fixture("latency_no_env_variables_job"),
                LATENCY_NO_ENV_VARIABLES_JOB_ERROR_REGEX_MESSAGE,
                marks=pytest.mark.polarion("CNV-10423"),
            ),
        ],
    )
    def test_job_failure_sriov_network(
        self,
        skip_when_no_sriov,
        unprivileged_client,
        checkup_ns,
        checkup_sriov_network,
        default_latency_configmap,
        latency_job,
        failure_message_regex,
        latency_job_failure,
    ):
        verify_failure_reason_in_log(
            unprivileged_client=unprivileged_client,
            job=latency_job,
            checkup_ns=checkup_ns,
            failure_message_regex=failure_message_regex,
        )

    @pytest.mark.parametrize(
        "latency_configmap, failure_message_regex",
        [
            pytest.param(
                pytest.lazy_fixture("latency_nonexistent_nad_configmap"),
                LATENCY_NONEXISTENT_NAD_CONFIGMAP_ERROR_REGEX_MESSAGE,
                marks=pytest.mark.polarion("CNV-10424"),
            ),
            pytest.param(
                pytest.lazy_fixture("latency_nonexistent_namespace_configmap"),
                LATENCY_NONEXISTENT_NAMESPACE_CONFIGMAP_ERROR_REGEX_MESSAGE,
                marks=pytest.mark.polarion("CNV-10425"),
            ),
            pytest.param(
                pytest.lazy_fixture("latency_one_second_timeout_configmap"),
                CONDITION_TIMEOUT_REGEX_MESSAGE,
                marks=pytest.mark.polarion("CNV-10426"),
            ),
            pytest.param(
                pytest.lazy_fixture("latency_zero_milliseconds_configmap"),
                LATENCY_ZERO_MILLISECONDS_CONFIGMAP_ERROR_REGEX_MESSAGE,
                marks=pytest.mark.polarion("CNV-10427"),
            ),
            pytest.param(
                pytest.lazy_fixture("latency_nonexistent_node_configmap"),
                CONDITION_TIMEOUT_REGEX_MESSAGE,
                marks=pytest.mark.polarion("CNV-10428"),
            ),
        ],
    )
    def test_configmap_error_job_failure_sriov_network(
        self,
        skip_when_no_sriov,
        unprivileged_client,
        checkup_ns,
        checkup_sriov_network,
        latency_configmap,
        latency_job,
        failure_message_regex,
        latency_job_failure,
    ):
        verify_failure_reason_in_log(
            unprivileged_client=unprivileged_client,
            job=latency_job,
            checkup_ns=checkup_ns,
            failure_message_regex=failure_message_regex,
        )
