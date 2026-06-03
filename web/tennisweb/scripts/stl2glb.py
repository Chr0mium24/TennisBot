#!/usr/bin/env python3
"""Convert Omni3 STL files to package-owned binary glTF (.glb) assets."""
import os
import struct
import json
import numpy as np
from stl import mesh as stl_mesh
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parents[2]
mesh_dir = os.environ.get('OMNI3_MESH_DIR')
if mesh_dir:
    DEFAULT_SRC = Path(mesh_dir)
else:
    omni3_ws = os.environ.get('OMNI3_WS')
    DEFAULT_SRC = (
        Path(omni3_ws) / 'src/robot/omni3_description/meshes'
        if omni3_ws
        else Path('/dev/null/omni3_description/meshes')
    )

SRC = DEFAULT_SRC
DST = Path(os.environ.get('TENNIS_SCENE_MODEL_DIR', REPO_ROOT / 'packages/tennis-scene/src/assets'))
DST.mkdir(parents=True, exist_ok=True)

GLTF_MAGIC = 0x46546C67
GLTF_VERSION = 2
JSON_CHUNK = 0x4E4F534A
BIN_CHUNK = 0x004E4942


def pad_json(data: bytes) -> bytes:
    rem = len(data) % 4
    return data if rem == 0 else data + b' ' * (4 - rem)


def pad_bin(data: bytes) -> bytes:
    rem = len(data) % 4
    return data if rem == 0 else data + b'\x00' * (4 - rem)


def stl_to_glb(stl_path: Path, glb_path: Path) -> None:
    m = stl_mesh.Mesh.from_file(str(stl_path))

    # STL stores triangles: each face has a normal + 3 vertices.
    # We de-duplicate vertices and store indexed geometry.
    all_verts = m.vectors.reshape(-1, 3)
    face_normals = m.normals.astype(np.float32)
    rounded = np.round(all_verts, decimals=6)
    _, idx, inv = np.unique(rounded, axis=0, return_index=True, return_inverse=True)
    verts = all_verts[idx].astype(np.float32)

    # Normals: face normals, expanded per-index by averaging shared faces
    per_vert_normals = np.zeros((len(verts), 3), dtype=np.float32)
    count = np.zeros(len(verts), dtype=np.float32)
    for i in range(len(inv)):
        per_vert_normals[inv[i]] += face_normals[i // 3]
        count[inv[i]] += 1
    count = np.maximum(count, 1)
    per_vert_normals /= count[:, None]
    norms = (per_vert_normals / np.linalg.norm(per_vert_normals, axis=1, keepdims=True)).astype(np.float32)

    indices = inv.astype(np.uint32)

    # Build flat interleaved buffer: pos(3f) + norm(3f) per vertex
    buf_parts: list[bytes] = []
    vert_byte_len = 0
    for v, n in zip(verts, norms):
        buf_parts.append(struct.pack('<ffffff', v[0], v[1], v[2], n[0], n[1], n[2]))
        vert_byte_len += 24

    # Indices after vertices (need alignment)
    align_pad = b''
    if vert_byte_len % 4:
        align_pad = b'\x00' * (4 - vert_byte_len % 4)
    buf_parts.append(align_pad)
    idx_offset = vert_byte_len + len(align_pad)
    idx_bytes = indices.tobytes()
    buf_parts.append(idx_bytes)
    buf_parts.append(b'\x00' * ((4 - len(idx_bytes) % 4) % 4))
    total_bin = b''.join(buf_parts)

    glm = {
        'asset': {'version': '2.0', 'generator': 'stl2glb'},
        'scene': 0,
        'scenes': [{'nodes': [0]}],
        'nodes': [{'mesh': 0}],
        'meshes': [{
            'primitives': [{
                'attributes': {'POSITION': 0, 'NORMAL': 1},
                'indices': 2,
                'mode': 4,
            }],
        }],
        'accessors': [
            {
                'bufferView': 0, 'componentType': 5126, 'count': len(verts),
                'type': 'VEC3',
                'min': [float(v) for v in verts.min(axis=0)],
                'max': [float(v) for v in verts.max(axis=0)],
            },
            {
                'bufferView': 1, 'componentType': 5126, 'count': len(verts),
                'type': 'VEC3',
            },
            {
                'bufferView': 2, 'componentType': 5125, 'count': len(indices),
                'type': 'SCALAR',
            },
        ],
        'bufferViews': [
            {'buffer': 0, 'byteOffset': 0, 'byteLength': vert_byte_len, 'byteStride': 24},
            {'buffer': 0, 'byteOffset': 12, 'byteLength': vert_byte_len, 'byteStride': 24},
            {'buffer': 0, 'byteOffset': idx_offset, 'byteLength': len(idx_bytes)},
        ],
        'buffers': [{'byteLength': len(total_bin)}],
    }

    glm_json = json.dumps(glm).encode('utf-8')
    glm_json = pad_json(glm_json)

    total_len = 12 + 8 + len(glm_json) + 8 + len(total_bin)
    header = struct.pack('<III', GLTF_MAGIC, GLTF_VERSION, total_len)
    json_hdr = struct.pack('<II', len(glm_json), JSON_CHUNK)
    bin_hdr = struct.pack('<II', len(total_bin), BIN_CHUNK)

    with open(glb_path, 'wb') as f:
        f.write(header + json_hdr + glm_json + bin_hdr + total_bin)
    print(f'  {glb_path.name}  {len(verts)} verts  {len(indices)} idx')


def main():
    for name in ['base', 'rim', 'roller']:
        stl = SRC / f'{name}.stl'
        glb = DST / f'{name}.glb'
        if stl.exists():
            print(f'{name}:')
            stl_to_glb(stl, glb)
        else:
            print(f'  MISSING: {stl}')


if __name__ == '__main__':
    main()
