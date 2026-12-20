"""Portable Tachyon scenes in orthographic camera coordinates. Native images use the host."""
from pathlib import Path
import shutil
import subprocess
import numpy as np
from .geometry import segments


def triplet(v):
    return "%.8g %.8g %.8g" % tuple(v)


def tachyon(path, scene, camera, position, width, height, aa=12):
    """Only the active chromosome is represented, independent of unrelated host objects."""
    path = Path(path)
    axes = np.array([camera[k] for k in ("right", "up", "forward")], float)
    center = np.array(camera["center"], float)
    span = float(camera["width"])
    if not np.isfinite(span) or span <= 0 or not np.isfinite(axes).all():
        raise ValueError("Fit the model before exporting its camera.")
    scale = 1 / camera["height"] if "height" in camera else width / height / span
    radius = scale * scene.radius
    depth = np.linalg.norm(scene.xyz - center, axis=1).max() * scale + radius + 2
    with path.open("x", encoding="ascii") as out:
        out.write(f"""# CNDB trajectory position {position} (zero-based)
# tachyon {path.name} -fullshade -auto_skylight 1.3 -aasamples {aa} -res {width} {height} -format TARGA -o {path.stem}.tga
Begin_Scene
Resolution {width} {height}
Shader_Mode Full
 Trans_VMD
End_Shader_Mode
Camera
 Projection Orthographic
 Zoom 1
 Aspectratio 1
 Antialiasing {aa}
 Raydepth 30
 Center 0 0 {-depth:g}
 Viewdir 0 0 1
 Updir 0 1 0
End_Camera
Directional_Light Direction 0.1 -0.1 1 Color 1 1 1
Directional_Light Direction -1 -2 0.5 Color 1 1 1
Background 1 1 1
""")
        tube = radius / 3 if scene.style == "Beads" else radius
        for points, colors in segments(scene):
            previous = None
            for point, color in zip((points-center) @ axes.T * scale, colors):
                xyz = triplet(point)
                texture = (f"Texture Ambient 0.12 Diffuse 0.8 Specular 0 Opacity {scene.opacity:g}\n"
                           f" Phong Plastic 0.05 Phong_size 36 Color {triplet(color)} TexFunc 0\n")
                if previous is not None and xyz != previous:
                    out.write(f"FCylinder Base {previous} Apex {xyz} Rad {tube:g}\n" + texture)
                out.write(f"Sphere Center {xyz} Rad {radius:g}\n" + texture)
                previous = xyz
        out.write("End_Scene\n")


def mp4(folder, fps):
    ffmpeg = shutil.which("ffmpeg") or next((p for p in (
        "/opt/homebrew/bin/ffmpeg", "/usr/local/bin/ffmpeg",
        "/Applications/ChimeraX_Daily.app/Contents/bin/ffmpeg",
        "/Applications/ChimeraX.app/Contents/bin/ffmpeg") if Path(p).is_file()), None)
    if not ffmpeg:
        raise ValueError("Images saved. Install FFmpeg for MP4.")
    result = subprocess.run([ffmpeg, "-v", "error", "-nostdin", "-n", "-framerate", str(fps),
                             "-i", "frame-%06d.png", "-vf", "pad=ceil(iw/2)*2:ceil(ih/2)*2",
                             "-c:v", "libx264", "-pix_fmt", "yuv420p", "-movflags", "+faststart",
                             "trajectory.mp4"], cwd=folder, capture_output=True)
    if result.returncode:
        raise RuntimeError("Images saved. " + result.stderr.decode(errors="replace")[:220])
