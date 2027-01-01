import pytest

from utilities.hco import ResourceEditorValidateHCOReconcile


@pytest.fixture()
def virt_handler_daemonset_with_bad_image(virt_handler_daemonset_scope_module):
    with ResourceEditorValidateHCOReconcile(
        patches={
            virt_handler_daemonset_scope_module: {
                "spec": {
                    "template": {
                        "spec": {
                            "containers": [
                                {"name": "virt-handler", "image": "bad_image"}
                            ]
                        }
                    }
                }
            }
        }
    ):
        yield
