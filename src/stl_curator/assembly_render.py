"""Stream STL triangles into one shared depth buffer per assembly view."""

from pathlib import Path

import numpy as np
from PIL import Image

from .assembly import _bounds
from .duplicate_geometry import _chunks

_SIZE = 1536
_VERTEX = """#version 330
layout(location=0) in vec3 pos;
out vec3 point;
void main() {
    point = pos;
    gl_Position = vec4(pos.xy, -pos.z, 1.0);
}
"""
_FRAGMENT = """#version 330
in vec3 point;
out vec4 color;
void main() {
    vec3 n = normalize(cross(dFdx(point), dFdy(point)));
    float light = 0.28 + 0.28*n.z
        + 0.48*max(0., dot(n, normalize(vec3(-0.6,0.9,0.5))))
        + 0.18*max(0., n.x);
    color = vec4(vec3(0.95,0.82,0.68)*light, 1.);
}
"""


def _setup() -> None:
    from OpenGL import GL as gl
    from OpenGL.GL import shaders

    gl.glBindFramebuffer(gl.GL_FRAMEBUFFER, gl.glGenFramebuffers(1))
    for slot, fmt in [
        (gl.GL_COLOR_ATTACHMENT0, gl.GL_RGB8),
        (gl.GL_DEPTH_ATTACHMENT, gl.GL_DEPTH_COMPONENT24),
    ]:
        buffer = gl.glGenRenderbuffers(1)
        gl.glBindRenderbuffer(gl.GL_RENDERBUFFER, buffer)
        gl.glRenderbufferStorage(gl.GL_RENDERBUFFER, fmt, _SIZE, _SIZE)
        gl.glFramebufferRenderbuffer(gl.GL_FRAMEBUFFER, slot, gl.GL_RENDERBUFFER, buffer)
    if gl.glCheckFramebufferStatus(gl.GL_FRAMEBUFFER) != gl.GL_FRAMEBUFFER_COMPLETE:
        raise ValueError("Unable to create assembly render target")
    gl.glViewport(0, 0, _SIZE, _SIZE)
    gl.glClearColor(0.96, 0.955, 0.94, 1)
    gl.glEnable(gl.GL_DEPTH_TEST)
    gl.glBindVertexArray(gl.glGenVertexArrays(1))
    gl.glBindBuffer(gl.GL_ARRAY_BUFFER, gl.glGenBuffers(1))
    gl.glVertexAttribPointer(0, 3, gl.GL_FLOAT, gl.GL_FALSE, 12, None)
    gl.glEnableVertexAttribArray(0)
    gl.glUseProgram(
        shaders.compileProgram(
            shaders.compileShader(_VERTEX, gl.GL_VERTEX_SHADER),
            shaders.compileShader(_FRAGMENT, gl.GL_FRAGMENT_SHADER),
        )
    )


def render_views(paths: list[Path], output: Path, name: str, up: str) -> None:
    """Render two opposing views using one transform for all parts."""
    import pyrender
    from OpenGL import GL as gl

    bounds = np.stack([_bounds(path) for path in paths])
    low, high = bounds[:, 0].min(axis=0), bounds[:, 1].max(axis=0)
    center = (low + high) * 0.5
    radius = np.linalg.norm(high - low) * 0.52
    renderer = pyrender.OffscreenRenderer(_SIZE, _SIZE)
    try:
        # Keep one GPU triangle buffer, even for multi-million face exports.
        if renderer._platform is None:
            raise ValueError("OpenGL platform unavailable")
        renderer._platform.make_current()
        _setup()
        for view, sign in [("front", 1), ("back", -1)]:
            eye = np.array([0.5 * sign, -sign, 0.35])
            eye /= np.linalg.norm(eye)
            if up == "y":
                eye = np.array([eye[0], eye[2], -eye[1]])
            right = np.cross([0, 1, 0] if up == "y" else [0, 0, 1], eye)
            right /= np.linalg.norm(right)
            basis = np.column_stack((right, np.cross(eye, right), eye)) / radius
            gl.glClear(gl.GL_COLOR_BUFFER_BIT)
            gl.glClear(gl.GL_DEPTH_BUFFER_BIT)
            for path in paths:
                for batch in _chunks(path, {}):
                    xyz = ((batch.reshape(-1, 3) - center) @ basis).astype("f")
                    gl.glBufferData(gl.GL_ARRAY_BUFFER, xyz.nbytes, xyz, gl.GL_STREAM_DRAW)
                    gl.glDrawArrays(gl.GL_TRIANGLES, 0, len(xyz))
            data = gl.glReadPixels(0, 0, _SIZE, _SIZE, gl.GL_RGB, gl.GL_UNSIGNED_BYTE)
            image = Image.frombytes("RGB", (_SIZE, _SIZE), data).transpose(
                Image.Transpose.FLIP_TOP_BOTTOM
            )
            if np.ptp(np.asarray(image)[:, :, 0]) == 0:
                raise ValueError("Renderer found no visible geometry")
            with (output / f"{name}-{view}.webp").open("xb") as stream:
                image.resize((1024, 1024), Image.Resampling.LANCZOS).save(
                    stream, "WEBP", quality=92
                )
    finally:
        renderer.delete()
