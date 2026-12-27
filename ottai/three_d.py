"""3D model generation with Blender running headless."""
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

from . import background, extras

WRAPPER = """
import bpy, sys
script, output = sys.argv[sys.argv.index("--") + 1:]
bpy.ops.wm.read_factory_settings(use_empty=True)
exec(compile(open(script).read(), script, "exec"), {"__name__": "__main__"})
if not bpy.context.scene.objects:
    raise RuntimeError("The script created no objects")
if output.endswith(".glb"):
    bpy.ops.export_scene.gltf(filepath=output, export_format="GLB")
elif hasattr(bpy.ops.wm, "stl_export"):
    bpy.ops.wm.stl_export(filepath=output)
else:
    bpy.ops.export_mesh.stl(filepath=output)
"""


def make(name, script, cwd, sandbox=False):
    if not re.fullmatch(r"[\w-]+\.(glb|stl)", name):
        raise ValueError("name must be letters, digits, - or _ ending in .glb or .stl")
    blender = shutil.which("blender")
    if not blender:
        raise RuntimeError("Blender is not installed. Get it from blender.org and put it on PATH.")
    folder = cwd / "models"
    folder.mkdir(exist_ok=True)
    source, output = folder / (name + ".py"), folder / name
    source.write_text(script)
    output.unlink(missing_ok=True)
    with tempfile.TemporaryDirectory(dir=folder) as temp:
        wrapper = Path(temp) / "wrapper.py"
        wrapper.write_text(WRAPPER)
        command = [blender, "--background", "--factory-startup", "--python-exit-code", "1",
                   "--python", str(wrapper), "--", str(source), str(output)]
        if sandbox:
            import shlex
            command = extras.sandboxed(shlex.join(command), cwd)
        result = subprocess.run(command, capture_output=True, text=True, errors="replace",
                                timeout=600, env=background.clean_env(), stdin=subprocess.DEVNULL)
    if "No module named 'numpy'" in result.stdout + result.stderr:
        raise RuntimeError("This Blender needs numpy for .glb export: install python3-numpy.")
    if result.returncode or not output.exists():
        raise RuntimeError(f"Blender failed:\n{(result.stdout + result.stderr)[-3000:]}")
    return f"Created models/{name} ({output.stat().st_size:,} bytes)"


def listing(cwd):
    files = [p for p in (cwd / "models").glob("*.glb") if p.is_file() and not p.is_symlink()]
    return [{"name": p.name, "time": p.stat().st_mtime_ns} for p in sorted(files, key=lambda p: p.stat().st_mtime_ns)]
