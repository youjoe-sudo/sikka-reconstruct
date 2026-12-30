#!/usr/bin/env python3
"""Cut a reconstructed mesh into small pieces a phone can draw, plus a coarse
collision version of each piece.

usage: make_mesh.py <mesh.ply> <out dir> [chunk_tris] [collision_tris]
Writes <out>/mesh.json and <out>/chunk-*.glb, <out>/hit-*.glb
"""
import json
import os
import sys

import trimesh
import numpy as np


def simplify(mesh, target):
    if len(mesh.faces) <= target:
        return mesh
    try:
        return mesh.simplify_quadric_decimation(face_count=target)
    except Exception as exc:  # fast_simplification missing or failed
        print('simplify failed:', exc)
        return mesh


def main():
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    src, out = sys.argv[1], sys.argv[2]
    chunk_tris = int(sys.argv[3]) if len(sys.argv) > 3 else 120000
    hit_tris = int(sys.argv[4]) if len(sys.argv) > 4 else 2000
    os.makedirs(out, exist_ok=True)

    scene = trimesh.load(src, force='mesh')
    if isinstance(scene, trimesh.Scene):
        mesh = trimesh.util.concatenate([g for g in scene.geometry.values()])
    else:
        mesh = scene
    mesh.merge_vertices()
    mesh.remove_unreferenced_vertices()
    print('loaded', len(mesh.vertices), 'verts', len(mesh.faces), 'faces')

    lo, hi = mesh.bounds
    span = hi - lo
    # split the longest two axes in two, keep the smallest axis whole: 4 pieces
    order = np.argsort(span)[::-1]
    cuts = []
    for axis in order[:2]:
        mid = (lo[axis] + hi[axis]) / 2
        cuts.append((axis, mid))

    pieces = []
    for ix in (0, 1):
        for iy in (0, 1):
            pieces.append([(cuts[0][0], ix, cuts[0][1]), (cuts[1][0], iy, cuts[1][1])])

    chunk_files, hit_files = [], []
    for n, rules in enumerate(pieces):
        mask = np.ones(len(mesh.faces), dtype=bool)
        centres = mesh.triangles_center
        for axis, side, mid in rules:
            mask &= (centres[:, axis] >= mid) if side else (centres[:, axis] < mid)
        if not mask.any():
            continue
        part = mesh.submesh([np.where(mask)[0]], append=True)[0]
        part = simplify(part, chunk_tris)
        cname = f'chunk-{n}.glb'
        part.export(os.path.join(out, cname))
        chunk_files.append({
            'file': cname,
            'tris': int(len(part.faces)),
            'bounds': [[round(float(v), 3) for v in part.bounds[0]],
                       [round(float(v), 3) for v in part.bounds[1]]],
        })

        hit = simplify(part, hit_tris)
        hname = f'hit-{n}.glb'
        hit.export(os.path.join(out, hname))
        hit_files.append({'file': hname, 'tris': int(len(hit.faces))})

    meta = {
        'kind': 'mesh',
        'source': {'verts': int(len(mesh.vertices)), 'tris': int(len(mesh.faces))},
        'bounds': [[round(float(v), 3) for v in lo], [round(float(v), 3) for v in hi]],
        'chunks': chunk_files,
        'collision': hit_files,
    }
    with open(os.path.join(out, 'mesh.json'), 'w') as f:
        json.dump(meta, f)
    total = sum(c['tris'] for c in chunk_files)
    size = sum(os.path.getsize(os.path.join(out, c['file'])) for c in chunk_files)
    print(f'chunks {len(chunk_files)}, tris {total}, glb bytes {size}')


if __name__ == '__main__':
    main()
