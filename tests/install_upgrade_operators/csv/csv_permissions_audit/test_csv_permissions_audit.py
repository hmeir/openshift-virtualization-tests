import logging

import pytest
import yaml
from ocp_resources.resource import Resource
from pytest_testconfig import config as py_config

from tests.install_upgrade_operators.csv.csv_permissions_audit.utils import (
    get_csv_permissions,
)
from utilities.constants import (
    CDI_OPERATOR,
    HOSTPATH_PROVISIONER_OPERATOR,
)

LOGGER = logging.getLogger(__name__)


@pytest.fixture()
def global_permission_from_csv(cnv_operators_matrix__function__, csv_permissions):
    for service_account_name, all_permissions in csv_permissions.items():
        if cnv_operators_matrix__function__ == service_account_name:
            return {
                "permission": all_permissions.get("permission", []),
                "cluster_permission": all_permissions.get("cluster_permission", []),
            }


@pytest.fixture(scope="module")
def csv_permissions():
    return get_csv_permissions(
        namespace=py_config["hco_namespace"],
        csv_name_starts_with=py_config["hco_cr_name"],
    )


@pytest.mark.polarion("CNV-9548")
def test_global_csv_permissions(
    cnv_operators_matrix__function__, global_permission_from_csv
):
    if (
        cnv_operators_matrix__function__ == HOSTPATH_PROVISIONER_OPERATOR
        or cnv_operators_matrix__function__ == "kubevirt-operator"
    ):
        pytest.skip(
            f"{cnv_operators_matrix__function__} global permission validation is not addressed in current branch"
        )
    error_message = f"Found global permission for {cnv_operators_matrix__function__}"
    errors = {}
    for key in global_permission_from_csv:
        error_list = []
        for _permission_entry in global_permission_from_csv[key]:
            LOGGER.info(f"Permission is: {_permission_entry}")
            if "*" in _permission_entry["verbs"]:
                # whitelist the cdi owned resources for cdi operator
                if cnv_operators_matrix__function__ == CDI_OPERATOR and all(
                    Resource.ApiGroup.CDI_KUBEVIRT_IO in entry
                    for entry in _permission_entry["apiGroups"]
                ):
                    continue
                else:
                    error_list.append(_permission_entry)
        if error_list:
            errors[key] = error_list
    if errors:
        LOGGER.error(yaml.dump(errors))
        raise AssertionError(error_message)
