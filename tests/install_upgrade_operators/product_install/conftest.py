import logging

import bitmath
import packaging
import pytest
from ocp_resources.cluster_service_version import ClusterServiceVersion
from ocp_resources.hyperconverged import HyperConverged
from ocp_resources.installplan import InstallPlan
from ocp_resources.persistent_volume import PersistentVolume
from ocp_resources.resource import get_client
from ocp_utilities.infra import cluster_resource
from pytest_testconfig import py_config

from utilities.constants import (
    HCO_CATALOG_SOURCE,
    HCO_SUBSCRIPTION,
    PRODUCTION_CATALOG_SOURCE,
    TIMEOUT_5MIN,
    TIMEOUT_10MIN,
    StorageClassNames,
)
from utilities.infra import (
    create_ns,
    get_cluster_platform,
    get_cnv_version_by_iib,
    get_csv_by_name,
    get_latest_z_stream,
)
from utilities.operator import (
    create_catalog_source,
    create_operator,
    create_operator_group,
    create_subscription,
    get_hco_csv_name_by_version,
    get_install_plan_from_subscription,
    wait_for_catalogsource_ready,
)

INSTALLATION_VERSION_MISMATCH = "98"
LOCAL_BLOCK_HPP = "local-block-hpp"
LOGGER = logging.getLogger(__name__)


@pytest.fixture(scope="module")
def hyperconverged_catalog_source(admin_client, is_production_source, cnv_image_url):
    if is_production_source:
        LOGGER.info(
            "No creation or update to catalogsource is needed for installation from production source."
        )
        return
    LOGGER.info(f"Creating catalog source {HCO_CATALOG_SOURCE}")
    catalog_source = create_catalog_source(
        catalog_name=HCO_CATALOG_SOURCE,
        image=cnv_image_url,
    )
    wait_for_catalogsource_ready(
        admin_client=admin_client,
        catalog_name=HCO_CATALOG_SOURCE,
    )
    return catalog_source


@pytest.fixture(scope="module")
def created_cnv_namespace(admin_client):
    cnv_namespace_name = py_config["hco_namespace"]
    yield from create_ns(
        admin_client=admin_client,
        name=cnv_namespace_name,
        teardown=False,
        labels={
            "pod-security.kubernetes.io/enforce": "privileged",
            "security.openshift.io/scc.podSecurityLabelSync": "false",
        },
    )


@pytest.fixture(scope="module")
def created_cnv_operator_group(created_cnv_namespace):
    cnv_namespace_name = created_cnv_namespace.name
    return create_operator_group(
        namespace_name=cnv_namespace_name,
        operator_group_name="openshift-cnv-group",
        target_namespaces=[cnv_namespace_name],
    )


@pytest.fixture(scope="module")
def installed_cnv_subscription(
    is_production_source,
    hyperconverged_catalog_source,
    created_cnv_namespace,
):
    catalogsource_name = (
        PRODUCTION_CATALOG_SOURCE
        if is_production_source
        else hyperconverged_catalog_source.name
    )
    return create_subscription(
        subscription_name=HCO_SUBSCRIPTION,
        package_name=py_config["hco_cr_name"],
        namespace_name=created_cnv_namespace.name,
        catalogsource_name=catalogsource_name,
    )


@pytest.fixture(scope="module")
def updated_subscription_with_install_plan(installed_cnv_subscription):
    return get_install_plan_from_subscription(subscription=installed_cnv_subscription)


@pytest.fixture(scope="module")
def cnv_install_plan_installed(
    admin_client,
    created_cnv_namespace,
    updated_subscription_with_install_plan,
    cnv_version_to_install,
):
    install_plan = cluster_resource(InstallPlan)(
        client=admin_client,
        name=updated_subscription_with_install_plan,
        namespace=created_cnv_namespace.name,
    )
    install_plan.wait_for_status(
        status=install_plan.Status.COMPLETE, timeout=TIMEOUT_5MIN
    )
    csv = get_csv_by_name(
        csv_name=get_hco_csv_name_by_version(cnv_target_version=cnv_version_to_install),
        admin_client=admin_client,
        namespace=created_cnv_namespace.name,
    )
    csv.wait_for_status(
        status=ClusterServiceVersion.Status.SUCCEEDED, timeout=TIMEOUT_10MIN
    )


@pytest.fixture(scope="module")
def installed_openshift_virtualization(
    admin_client,
    disabled_default_sources_in_operatorhub_scope_module,
    hyperconverged_catalog_source,
    created_cnv_namespace,
    created_cnv_operator_group,
    installed_cnv_subscription,
    cnv_install_plan_installed,
):
    LOGGER.info("Installed Openshift Virtualization, without creating HCO CR.")
    yield


@pytest.fixture(scope="module")
def created_hco_cr(created_cnv_namespace, installed_openshift_virtualization):
    return create_operator(
        operator_class=HyperConverged,
        operator_name=py_config["hco_cr_name"],
        namespace_name=created_cnv_namespace.name,
    )


@pytest.fixture(scope="module")
def cluster_backend_storage():
    backend_storage = None
    cluster_platform = get_cluster_platform()
    if cluster_platform == "Azure":
        backend_storage = "managed-csi"
    elif cluster_platform == "AWS":
        backend_storage = "gp3-csi"
    elif cluster_platform == "OpenStack":
        backend_storage = LOCAL_BLOCK_HPP
    else:
        backend_storage = StorageClassNames.CEPH_RBD_VIRTUALIZATION
    return backend_storage


@pytest.fixture(scope="module")
def hpp_volume_size(cluster_backend_storage):
    hpp_volume_size = "70Gi"
    if cluster_backend_storage == LOCAL_BLOCK_HPP:
        persistent_volumes = cluster_resource(PersistentVolume).get(
            dyn_client=get_client(),
            label_selector=f"storage.openshift.com/local-volume-owner-name={cluster_backend_storage}",
        )
        for persistent_volume in persistent_volumes:
            persistent_volume_size = persistent_volume.instance.spec.capacity.storage
            if bitmath.parse_string_unsafe(
                persistent_volume_size
            ) < bitmath.parse_string_unsafe(hpp_volume_size):
                hpp_volume_size = persistent_volume_size
    return hpp_volume_size


@pytest.fixture(scope="session")
def cnv_version_to_install(
    is_production_source, openshift_current_version, cnv_image_url
):
    latest_z_stream = None
    if is_production_source:
        ocp_version = packaging.version.parse(version=openshift_current_version)
        minor_version = f"{ocp_version.major}.{ocp_version.minor}"
        latest_z_stream = get_latest_z_stream(minor_version=f"v{minor_version}")
        LOGGER.info(
            f"Using production catalog source for: {minor_version}. "
            f"CNV latest released version: {latest_z_stream}"
        )
    else:
        latest_z_stream = get_cnv_version_by_iib(iib=cnv_image_url.split(":")[-1])
        LOGGER.info(
            f"Using iib image {cnv_image_url}: CNV version "
            f"associated: {latest_z_stream}"
        )
    if not latest_z_stream:
        pytest.exit(
            reason="CNV version can't be determined for this run",
            returncode=INSTALLATION_VERSION_MISMATCH,
        )
    return latest_z_stream
