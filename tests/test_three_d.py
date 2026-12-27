import shutil
from pathlib import Path

import pytest

from ottai import three_d


def test_rejects_paths():
    with pytest.raises(ValueError):
        three_d.make("../x.glb", "", Path.cwd())


@pytest.mark.skipif(not shutil.which("blender"), reason="Blender not installed")
def test_blender_exports_glb():
    three_d.make("cube.glb", "import bpy\nbpy.ops.mesh.primitive_cube_add()", Path.cwd())
    assert Path("models/cube.glb").read_bytes()[:4] == b"glTF"
