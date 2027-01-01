from utilities.constants import Images, StorageClassNames
from utilities.storage import HppCsiStorageClass

CIRROS_QCOW2_IMG = f"{Images.Cirros.DIR}/{Images.Cirros.QCOW2_IMG}"
ALPINE_QCOW2_IMG = f"{Images.Alpine.DIR}/{Images.Alpine.QCOW2_IMG_VERSIONED}"
QUAY_FEDORA_CONTAINER_IMAGE = f"docker://{Images.Fedora.FEDORA_CONTAINER_IMAGE}"

DV_PARAMS = {
    "dv_name": "source-dv",
    "source": "http",
    "image": CIRROS_QCOW2_IMG,
    "dv_size": Images.Cirros.DEFAULT_DV_SIZE,
}

FEDORA_IMAGE = "quay.io/openshift-cnv/qe-cnv-tests-fedora:38"

ADMIN_NAMESPACE_PARAM = {"use_unprivileged_client": False}

HPP_STORAGE_CLASSES = [
    StorageClassNames.HOSTPATH,
    HppCsiStorageClass.Name.HOSTPATH_CSI_LEGACY,
    HppCsiStorageClass.Name.HOSTPATH_CSI_BASIC,
    HppCsiStorageClass.Name.HOSTPATH_CSI_PVC_BLOCK,
]

REGISTRY_STR = "registry"

CDI_UPLOAD = "cdi-upload"
INTERNAL_HTTP_CONFIGMAP_NAME = "internal-https-configmap"
