from utilities.constants import Images, StorageClassNames
from utilities.storage import HppCsiStorageClass


CIRROS_QCOW2_IMG = f"{Images.Cirros.DIR}/{Images.Cirros.QCOW2_IMG}"

DV_PARAMS = {
    "dv_name": "source-dv",
    "source": "http",
    "image": f"{Images.Cirros.DIR}/{Images.Cirros.QCOW2_IMG}",
    "dv_size": Images.Cirros.DEFAULT_DV_SIZE,
}

FEDORA_IMAGE = "quay.io/openshift-cnv/qe-cnv-tests-fedora:37"

NAMESPACE_PARAMS = {"use_unprivileged_client": False}

HPP_STORAGE_CLASSES = [
    StorageClassNames.HOSTPATH,
    HppCsiStorageClass.Name.HOSTPATH_CSI_LEGACY,
    HppCsiStorageClass.Name.HOSTPATH_CSI_BASIC,
    HppCsiStorageClass.Name.HOSTPATH_CSI_PVC_BLOCK,
]

REGISTRY_STR = "registry"
INTERNAL_HTTP_CONFIGMAP_NAME = "internal-https-configmap"
