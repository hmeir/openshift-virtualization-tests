import os

from ocp_utilities.must_gather import run_must_gather


def get_must_gather_output_file(path):
    return f"{path}/../output.log"


def get_must_gather_output_dir(must_gather_path):
    for item in os.listdir(must_gather_path):
        new_path = os.path.join(must_gather_path, item)
        if os.path.isdir(new_path):
            return new_path
    raise FileNotFoundError(f"No log directory was created in '{must_gather_path}'")


def collect_must_gather(
    must_gather_tmpdir,
    must_gather_image_url,
    script_name="/usr/bin/gather",
    flag_names=None,
):
    """
    Run must gather command and puts the content in directory.

    Args:
        must_gather_tmpdir (str): tmp dir for must gather data
        must_gather_image_url (str): image url for must gather command
        script_name (str): must-gather script name or path
        flag_names (list, optional): list of must-gather flags

    Returns:
        str: output directory with must gather content
    """
    output = run_must_gather(
        image_url=must_gather_image_url,
        target_base_dir=must_gather_tmpdir,
        script_name=script_name,
        flag_names=flag_names,
    )

    with open(os.path.join(must_gather_tmpdir, "output.log"), "w") as _file:
        _file.write(output)
    return get_must_gather_output_dir(must_gather_path=must_gather_tmpdir)


def get_must_gather_image_url(csv):
    must_gather_image = [
        image["image"]
        for image in csv.instance.spec.relatedImages
        if "must-gather" in image["name"]
    ]
    assert must_gather_image, (
        f"Csv: {csv.name}, "
        f"related images: {csv.instance.spec.relatedImages} "
        "does not have must gather image."
    )

    return must_gather_image[0]
