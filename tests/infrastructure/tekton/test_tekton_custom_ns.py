"""
Tekton Pipeline Use Cases
"""

import ast
import logging

import pytest
from ocp_resources.datavolume import DataVolume
from ocp_resources.pipeline import Pipeline
from ocp_resources.pipelineruns import PipelineRun
from ocp_resources.resource import Resource
from ocp_resources.ssp import SSP
from ocp_resources.utils import TimeoutExpiredError, TimeoutSampler
from ocp_resources.virtual_machine import VirtualMachine
from ocp_utilities.infra import cluster_resource

from utilities.constants import (
    TIMEOUT_5SEC,
    TIMEOUT_20SEC,
    TIMEOUT_30MIN,
    TIMEOUT_30SEC,
    Images,
)
from utilities.hco import ResourceEditorValidateHCOReconcile
from utilities.infra import create_ns, get_http_image_url, get_resources_by_name_prefix

pytestmark = pytest.mark.tier3

LOGGER = logging.getLogger(__name__)


WINDOWS_BIOS_INSTALLER_STR = "windows-bios-installer"
WINDOWS_EFI_INSTALLER_STR = "windows-efi-installer"
WINDOWS_CUSTOMIZE_STR = "windows-customize"
INSTALL_CD_ROM_NAME_STR = "installCDRomName"


AVAILABLE_PIPELINEREF = [
    WINDOWS_BIOS_INSTALLER_STR,
    WINDOWS_EFI_INSTALLER_STR,
    WINDOWS_CUSTOMIZE_STR,
]

PIPELINEREF_PARAMS = {
    WINDOWS_BIOS_INSTALLER_STR: {
        "allowReplaceInstallerTemplate": True,
        "baseDvNamespace": "namespace",
        INSTALL_CD_ROM_NAME_STR: f"{WINDOWS_BIOS_INSTALLER_STR}-cd-rom",
    },
    WINDOWS_EFI_INSTALLER_STR: {
        "baseDvNamespace": "namespace",
    },
}


def win_iso_download_url_for_pipelineref():
    return {
        "win10": {
            "winImageDownloadURL": get_http_image_url(
                image_directory=Images.Windows.ISO_WIN10_DIR,
                image_name=Images.Windows.WIN10_ISO_IMG,
            ),
        },
        "win11": {
            "winImageDownloadURL": get_http_image_url(
                image_directory=Images.Windows.ISO_WIN11_DIR,
                image_name=Images.Windows.WIN11_ISO_IMG,
            ),
        },
        "win2k22": {
            "winImageDownloadURL": get_http_image_url(
                image_directory=Images.Windows.ISO_WIN2022_DIR,
                image_name=Images.Windows.WIN2022_ISO_IMG,
            ),
        },
    }


@pytest.fixture(scope="session")
def custom_pipeline_namespace(admin_client):
    yield from create_ns(name="test-custom-pipeline-ns", admin_client=admin_client)


@pytest.fixture(scope="module")
def enabled_feature_gate_tekton_custom_ns(
    custom_pipeline_namespace,
    hyperconverged_resource_scope_module,
):
    def _wait_for_pipeline_update():
        sample = None
        try:
            for sample in TimeoutSampler(
                wait_timeout=TIMEOUT_20SEC,
                sleep=TIMEOUT_5SEC,
                func=lambda: [
                    pipelines.name
                    for pipelines in cluster_resource(Pipeline).get(
                        namespace=custom_pipeline_namespace.name
                    )
                ],
            ):
                if len(sample) == len(AVAILABLE_PIPELINEREF):
                    return sample
        except TimeoutExpiredError:
            LOGGER.error(
                f"Expected pipelines: {AVAILABLE_PIPELINEREF} doesn't match actual pipelines {sample}"
            )
            raise

    with ResourceEditorValidateHCOReconcile(
        patches={
            hyperconverged_resource_scope_module: {
                "spec": {
                    "featureGates": {"deployTektonTaskResources": True},
                    "tektonPipelinesNamespace": custom_pipeline_namespace.name,
                    "tektonTasksNamespace": custom_pipeline_namespace.name,
                }
            }
        },
        list_resource_reconcile=[SSP],
        wait_for_reconcile_post_update=True,
    ):
        yield _wait_for_pipeline_update()


@pytest.fixture()
def pipeline_dv_name(request):
    return request.param


@pytest.fixture()
def supported_pipelineref(request):
    return request.param


@pytest.fixture()
def params_pipelinerun(
    request,
    custom_pipeline_namespace,
    pipeline_dv_name,
):
    params_dict = request.param
    params_dict = ast.literal_eval(
        node_or_string=str(params_dict)
        .replace("windows", pipeline_dv_name)
        .replace("namespace", custom_pipeline_namespace.name)
    )

    if "2k22" in pipeline_dv_name:
        windows_version = pipeline_dv_name.split("win")[1]
        updated_params_dict = {
            "autounattendConfigMapName": f"windows{windows_version}-autounattend",
            "baseDvName": f"win{windows_version}",
            "isoDVName": f"win{windows_version}",
            "preferenceName": f"windows.{windows_version}",
        }
        params_dict.update(updated_params_dict)
    return {**params_dict, **win_iso_download_url_for_pipelineref()[pipeline_dv_name]}


@pytest.fixture()
def pipelinerun_from_pipeline_template(
    admin_client,
    pipeline_dv_name,
    custom_pipeline_namespace,
    supported_pipelineref,
    params_pipelinerun,
):
    with cluster_resource(PipelineRun)(
        name=f"{supported_pipelineref}-{pipeline_dv_name.split('win')[1]}-test",
        namespace=custom_pipeline_namespace.name,
        client=admin_client,
        params=params_pipelinerun,
        pipelineref=supported_pipelineref,
    ) as pipelinerun:
        pipelinerun.wait_for_conditions()
        yield pipelinerun
    LOGGER.info("Wait for Pipeline objects cleanup")
    [
        vm.delete(wait=True)
        for vm in get_resources_by_name_prefix(
            prefix=supported_pipelineref,
            namespace=custom_pipeline_namespace.name,
            api_resource_name=VirtualMachine,
        )
        if vm.exists
    ]
    [
        dv.delete(wait=True)
        for dv in get_resources_by_name_prefix(
            prefix=pipeline_dv_name,
            namespace=custom_pipeline_namespace.name,
            api_resource_name=DataVolume,
        )
    ]


@pytest.fixture()
def final_status_pipelinerun(pipelinerun_from_pipeline_template):
    try:
        for sample in TimeoutSampler(
            wait_timeout=TIMEOUT_30MIN,
            sleep=TIMEOUT_30SEC,
            func=lambda: pipelinerun_from_pipeline_template.instance.status.conditions[
                0
            ],
        ):
            if sample and sample["status"] != Resource.Condition.Status.UNKNOWN:
                # There are 3 conditions.status possible : Unknown, False, True.
                LOGGER.info(f"PipelineRun Condition : {sample}")
                return sample

    except TimeoutExpiredError:
        LOGGER.error(
            f"Pipelinerun: {pipelinerun_from_pipeline_template.name} , "
            f"Windows Version : {pipeline_dv_name} doesn't work within desired time"
            f"Preparing for VM teardown due to Timeout Error"
        )
        raise


@pytest.mark.polarion("CNV-9562")
@pytest.mark.dependency(name="test_tekton_feature_gate_enablement")
def test_tekton_feature_gate_enablement(enabled_feature_gate_tekton_custom_ns):
    assert sorted(enabled_feature_gate_tekton_custom_ns) == sorted(
        AVAILABLE_PIPELINEREF
    ), (
        f"All the expected tekton pipelines {AVAILABLE_PIPELINEREF} "
        f"are not available in {enabled_feature_gate_tekton_custom_ns}"
    )


@pytest.mark.parametrize(
    "params_pipelinerun,supported_pipelineref,pipeline_dv_name",
    [
        pytest.param(
            PIPELINEREF_PARAMS[WINDOWS_BIOS_INSTALLER_STR],
            WINDOWS_BIOS_INSTALLER_STR,
            "win10",
            marks=pytest.mark.polarion("CNV-10373"),
        ),
        pytest.param(
            PIPELINEREF_PARAMS[WINDOWS_EFI_INSTALLER_STR],
            WINDOWS_EFI_INSTALLER_STR,
            "win11",
            marks=pytest.mark.polarion("CNV-10374"),
        ),
        pytest.param(
            PIPELINEREF_PARAMS[WINDOWS_EFI_INSTALLER_STR],
            WINDOWS_EFI_INSTALLER_STR,
            "win2k22",
            marks=pytest.mark.polarion("CNV-10375"),
        ),
    ],
    indirect=True,
)
@pytest.mark.dependency(depends=["test_tekton_feature_gate_enablement"])
def test_run_pipelines_in_custom_namespace(
    custom_pipeline_namespace,
    enabled_feature_gate_tekton_custom_ns,
    pipelinerun_from_pipeline_template,
    final_status_pipelinerun,
):
    assert (
        final_status_pipelinerun.status == Resource.Condition.Status.TRUE
        and final_status_pipelinerun.type == Resource.Condition.Phase.SUCCEEDED
    ), "Pipelines Failed to succeed"
