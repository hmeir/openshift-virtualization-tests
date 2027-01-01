import pytest
from ocp_resources.resource import Resource

pytestmark = [pytest.mark.post_upgrade, pytest.mark.sno, pytest.mark.gating]
INSTANCETYPE_API_GROUP = Resource.ApiGroup.INSTANCETYPE_KUBEVIRT_IO


def get_instancetype_labels_for_test(instancetype):
    return (
        instancetype["label"][f"{INSTANCETYPE_API_GROUP}/memory"],
        instancetype["label"][f"{INSTANCETYPE_API_GROUP}/cpu"],
        instancetype["label"][f"{INSTANCETYPE_API_GROUP}/vendor"],
    )


@pytest.fixture(scope="module")
def vm_cluster_instancetypes_labels_and_spec(base_vm_cluster_instancetypes):
    return [
        {
            "name": instancetype.name,
            "label": instancetype.labels,
            "spec": instancetype.instance.spec,
        }
        for instancetype in base_vm_cluster_instancetypes
    ]


@pytest.mark.polarion("CNV-10358")
def test_common_instancetype_labels(vm_cluster_instancetypes_labels_and_spec):
    failed_instance_types = []
    for cluster_instancetype in vm_cluster_instancetypes_labels_and_spec:
        memory_label, cpu_label, vendor_label = get_instancetype_labels_for_test(
            instancetype=cluster_instancetype
        )
        memory_spec = cluster_instancetype["spec"]["memory"]["guest"]
        cpu_spec = cluster_instancetype["spec"]["cpu"]["guest"]
        if (
            memory_label != memory_spec
            or cpu_label != str(cpu_spec)
            or vendor_label != "redhat.com"
        ):
            failed_instance_types.append(cluster_instancetype["name"])
    assert (
        not failed_instance_types
    ), f"The following instance types have miss match labels: {failed_instance_types}"
