"""
Pytest conftest file for CNV VMExport tests
"""

import base64

import pytest
from ocp_resources.configmap import ConfigMap
from ocp_resources.secret import Secret
from ocp_resources.virtual_machine import VirtualMachine
from ocp_resources.virtual_machine_export import VirtualMachineExport
from ocp_resources.virtual_machine_snapshot import VirtualMachineSnapshot
from ocp_utilities.infra import cluster_resource

from tests.storage.vm_export.utils import get_manifest_from_vmexport, get_manifest_url
from utilities.constants import OS_FLAVOR_CIRROS
from utilities.infra import create_ns
from utilities.virt import VirtualMachineForTests


@pytest.fixture()
def vmexport_from_vmsnapshot(
    unprivileged_client,
    cirros_snapshots_with_content,
):
    snapshot = cirros_snapshots_with_content[0]
    with cluster_resource(VirtualMachineExport)(
        name="vmexport-from-snapshot",
        namespace=snapshot.namespace,
        client=unprivileged_client,
        source_api_group=VirtualMachineSnapshot.api_group,
        source_kind=VirtualMachineExport.SourceKind.VM_SNAPSHOT,
        source_name=snapshot.name,
    ) as vmexport:
        vmexport.wait_for_status(status=VirtualMachineExport.Status.READY)
        yield vmexport


@pytest.fixture()
def vmexport_from_vmsnapshot_external_links(vmexport_from_vmsnapshot):
    yield vmexport_from_vmsnapshot.instance.status.links.external


@pytest.fixture()
def token_for_vmexport_from_vmsnapshot(vmexport_from_vmsnapshot):
    secret_name = f"export-token-{vmexport_from_vmsnapshot.name}"
    secret_object = cluster_resource(Secret)(
        name=secret_name, namespace=vmexport_from_vmsnapshot.namespace
    )
    assert secret_object.exists, f"Secret: '{secret_name}' not found"
    token_data = secret_object.instance.get("data", {}).get("token")
    assert token_data, f"No token in Secret {secret_name}"
    return base64.b64decode(s=token_data).decode(encoding="utf-8")


@pytest.fixture()
def vmexport_external_cert_file(
    tmpdir, vmexport_from_vmsnapshot, vmexport_from_vmsnapshot_external_links
):
    ca_cert_path = f"{tmpdir}/cacert.crt"
    cert = vmexport_from_vmsnapshot_external_links.get("cert")
    assert cert, f"External cert in vmexport {vmexport_from_vmsnapshot.name} not found"
    with open(ca_cert_path, "w") as ca_cert_file:
        ca_cert_file.write(cert)
    yield ca_cert_path


@pytest.fixture()
def secret_headers_for_vmexport_from_vmsnapshot(
    vmexport_from_vmsnapshot,
    vmexport_from_vmsnapshot_external_links,
    vmexport_external_cert_file,
    token_for_vmexport_from_vmsnapshot,
    namespace_vmexport_target,
):
    secret_manifest_url = get_manifest_url(
        vmexport_external_links=vmexport_from_vmsnapshot_external_links,
        manifest_type="auth-header-secret",
    )
    secret_yaml_file = get_manifest_from_vmexport(
        vmexport_cert_file=vmexport_external_cert_file,
        url=secret_manifest_url,
        token=token_for_vmexport_from_vmsnapshot,
        kind=Secret.kind,
    )
    with cluster_resource(Secret)(
        yaml_file=secret_yaml_file, namespace=namespace_vmexport_target.name
    ):
        yield


@pytest.fixture(scope="module")
def namespace_vmexport_target():
    yield from create_ns(name="vm-export-test-target")


@pytest.fixture()
def vmexport_from_vmsnapshot_manifest_url(vmexport_from_vmsnapshot_external_links):
    yield get_manifest_url(
        vmexport_external_links=vmexport_from_vmsnapshot_external_links,
        manifest_type="all",
    )


@pytest.fixture()
def configmap_with_vmexport_external_cert_vmsnapshot(
    vmexport_external_cert_file,
    vmexport_from_vmsnapshot_manifest_url,
    token_for_vmexport_from_vmsnapshot,
    namespace_vmexport_target,
):
    configmap_yaml_file = get_manifest_from_vmexport(
        vmexport_cert_file=vmexport_external_cert_file,
        url=vmexport_from_vmsnapshot_manifest_url,
        token=token_for_vmexport_from_vmsnapshot,
        kind=ConfigMap.kind,
    )
    with cluster_resource(ConfigMap)(
        yaml_file=configmap_yaml_file, namespace=namespace_vmexport_target.name
    ) as router_cert_configmap:
        yield router_cert_configmap


@pytest.fixture()
def vm_from_vmexport(
    vmexport_external_cert_file,
    vmexport_from_vmsnapshot_manifest_url,
    token_for_vmexport_from_vmsnapshot,
    namespace_vmexport_target,
    configmap_with_vmexport_external_cert_vmsnapshot,
    secret_headers_for_vmexport_from_vmsnapshot,
):
    vm_yaml_file = get_manifest_from_vmexport(
        vmexport_cert_file=vmexport_external_cert_file,
        url=vmexport_from_vmsnapshot_manifest_url,
        token=token_for_vmexport_from_vmsnapshot,
        kind=VirtualMachine.kind,
        namespace_vmexport_target=namespace_vmexport_target.name,
    )
    with cluster_resource(VirtualMachineForTests)(
        name="target-vm",
        namespace=namespace_vmexport_target.name,
        os_flavor=OS_FLAVOR_CIRROS,
        yaml_file=vm_yaml_file,
    ) as target_vm:
        yield target_vm
