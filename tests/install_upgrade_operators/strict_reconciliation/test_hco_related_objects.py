import pytest

from tests.install_upgrade_operators.strict_reconciliation.utils import (
    validate_related_objects,
)


pytestmark = [pytest.mark.post_upgrade, pytest.mark.sno, pytest.mark.gating]


class TestRelatedObjects:
    @pytest.mark.polarion("CNV-7267")
    def test_hco_related_objects(
        self,
        admin_client,
        hco_namespace,
        ocp_resource_by_name,
        related_object_from_hco_status,
    ):
        validate_related_objects(
            admin_client=admin_client,
            hco_namespace=hco_namespace,
            ocp_resource_by_name=ocp_resource_by_name,
            related_object_dict=related_object_from_hco_status,
        )
