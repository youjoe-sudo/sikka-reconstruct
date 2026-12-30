#!/usr/bin/env python3
"""Pack whatever geometry we reconstructed into something a game can take.

usage: to_package.py <out dir> <package dir> [session name]

Reads  <out>/viewer/strip.glb (photo walls) or <out>/mesh/chunk-*.glb (dense mesh)
       <out>/viewer/meta.json (camera path)
Writes <package dir>/chunk-XX.glb, hit-XX.glb, manifest.json, preview.png, README.md
"""
import datetime
import glob
import json
import os
import sys

import numpy as np
from PIL import Image, ImageDraw
import trimesh

README = """# Sikka Bnayos - street package

What this is: the geometry recovered from one street capture, cut into pieces a
game can stream, plus a coarse collision mesh, a map preview and this note.

Files
- `chunk-XX.glb`  visible geometry, metres, Y up, origin at the middle of the walk.
- `hit-XX.glb`    coarse collision mesh for the same piece (boxes around the walls).
- `manifest.json` bounds, piece list, sizes, camera path, geometry kind.
- `preview.png`   top-down map: camera path, wall pieces, bounds.

How to use it
1. Read `manifest.json`. `bounds` is the area the capture covers; `chunks` lists
   every visible piece with its own `bounds` and `hit` file.
2. Load each `chunk-XX.glb` as scenery and its `hit-XX.glb` as the collision body
   for that piece. Both share the same origin, so they line up with no offset.
3. `camera_path` is where the photos were taken, in order. Use it to place a
   spawn point or a route.
4. `kind` says what the geometry is: `strip` means photo walls along the walk
   (accurate photos, no real surfaces between them); `mesh` means a real
   reconstructed surface. A better capture or a better reconstruction can replace
   the files without changing how the game loads them: same names, same manifest
   fields.

Scale and honesty: units are metres as estimated from the photos; the strip is
not a closed street surface, so treat gaps as gaps, not as ground you can walk on.

Replacing the geometry with a better model
Keep the file names and the manifest fields. Export the new geometry as
`chunk-00.glb`, `chunk-01.glb`, ... in metres, Y up, origin at the middle of the
walk, with a matching `hit-XX.glb` collision mesh, then rewrite `manifest.json`
with the new piece list and bounds. Nothing in the game code changes: it reads
`manifest.json`, loads `chunk-*`, and puts `hit-*` where the collisions go.

Current limits (v1)
- Geometry is `strip`: photo walls along the walk. It is not a closed surface and
  has gaps where a wall piece could not be textured.
- Texture is one atlas; the whole strip is a single piece, so streaming is by
  session, not by area.
- Units and scale are estimated from the photos, not surveyed.
- No sky, no ground, no lighting: those are the game's job, not the package's.
"""


def load_strip(out):
    path = os.path.join(out, 'viewer', 'strip.glb')
    if not os.path.exists(path):
        return None
    scene = trimesh.load(path)
    if isinstance(scene, trimesh.Scene):
        meshes = [g for g in scene.geometry.values() if isinstance(g, trimesh.Trimesh)]
        if not meshes:
            return None
        mesh = trimesh.util.concatenate(meshes) if len(meshes) > 1 else meshes[0]
        # keep the first texture we find
        for g in scene.geometry.values():
            vis = getattr(g, 'visual', None)
            if vis is not None and getattr(vis, 'material', None) is not None and getattr(vis.material, 'image', None) is not None:
                mesh.visual = vis
                break
        return mesh
    return scene if isinstance(scene, trimesh.Trimesh) else None


def load_mesh(out):
    files = sorted(glob.glob(os.path.join(out, 'mesh', 'chunk-*.glb')))
    if not files:
        return None
    parts = [trimesh.load(f) for f in files]
    return files, parts


def wall_boxes(mesh):
    """One thin box per quad, so collision is cheap and follows the walls."""
    boxes = []
    v = mesh.vertices
    for tri in mesh.faces[::2]:
        pts = v[list(tri)]
        lo, hi = pts.min(axis=0), pts.max(axis=0)
        size = np.maximum(hi - lo, 0.05)
        box = trimesh.creation.box(extents=size)
        box.apply_translation((lo + hi) / 2)
        boxes.append(box)
    return boxes


def preview(path_pts, walls, bounds, file_out, chunk_bounds=None):
    w = h = 1000
    img = Image.new('RGB', (w, h), (16, 20, 26))
    d = ImageDraw.Draw(img)
    lo = np.array(bounds[0], dtype=float)
    hi = np.array(bounds[1], dtype=float)
    span = np.maximum(hi - lo, 1e-3)
    scale = (min(w, h) * 0.80) / max(span[0], span[2])
    ox = (w - span[0] * scale) / 2
    oy = (h - span[2] * scale) / 2

    def to_px(p):
        return ((p[0] - lo[0]) * scale + ox, (p[2] - lo[2]) * scale + oy)

    # grid every 5 m (or 1 m on tiny areas)
    step = 5.0 if max(span[0], span[2]) > 25 else (2.0 if max(span[0], span[2]) > 8 else 1.0)
    gx = np.arange(np.floor(lo[0] / step) * step, hi[0] + step, step)
    gz = np.arange(np.floor(lo[2] / step) * step, hi[2] + step, step)
    for x in gx:
        d.line([to_px([x, 0, lo[2]]), to_px([x, 0, hi[2]])], fill=(52, 62, 74))
    for z in gz:
        d.line([to_px([lo[0], 0, z]), to_px([hi[0], 0, z])], fill=(52, 62, 74))
    d.text((18, h - 34), 'grid %g m' % step, fill=(120, 135, 150))

    # the area each piece covers
    for cb in (chunk_bounds or []):
        a = to_px([cb[0][0], 0, cb[0][2]])
        b = to_px([cb[1][0], 0, cb[1][2]])
        d.rectangle([a, b], outline=(90, 200, 150), width=2)

    d.rectangle([to_px([lo[0], 0, lo[2]]), to_px([hi[0], 0, hi[2]])], outline=(80, 105, 130), width=2)
    for seg in walls:
        d.line([to_px(seg[0]), to_px(seg[1])], fill=(120, 190, 230), width=5)
    if len(path_pts) > 1:
        d.line([to_px(p) for p in path_pts], fill=(240, 190, 60), width=3)
        for p in path_pts:
            x, y = to_px(p)
            d.ellipse([x - 5, y - 5, x + 5, y + 5], fill=(255, 230, 140))

    # scale bar: 5 m
    bar = 5.0 * scale
    bx, by = 30, h - 70
    d.line([(bx, by), (bx + bar, by)], fill=(220, 230, 240), width=4)
    d.text((bx, by - 20), '5 m', fill=(220, 230, 240))

    d.text((18, 16), 'Sikka Bnayos - top view', fill=(220, 230, 240))
    d.text((18, 34), 'yellow: camera path   blue: photo walls   green: piece bounds', fill=(150, 165, 180))
    d.text((18, 52), 'area %.1f x %.1f m' % (span[0], span[2]), fill=(150, 165, 180))
    img.save(file_out)


def main():
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    out, pkg = sys.argv[1], sys.argv[2]
    session = sys.argv[3] if len(sys.argv) > 3 else ''
    os.makedirs(pkg, exist_ok=True)

    meta = {}
    mp = os.path.join(out, 'viewer', 'meta.json')
    if os.path.exists(mp):
        with open(mp) as f:
            meta = json.load(f)
    path_pts = [v['c'] for v in meta.get('views', [])]

    chunks = []
    kind = 'strip'
    strip = load_strip(out)
    if strip is not None:
        lo, hi = strip.bounds
        # the photo walls share one texture atlas, so cutting them up would copy
        # the whole atlas into every piece. One piece keeps the package small.
        groups = [list(range(len(strip.faces)))]
        walls = []
        for n, idx in enumerate(groups):
            if not idx:
                continue
            part = strip.submesh([idx], append=False)
            part = part[0] if isinstance(part, (list, tuple)) else part
            name = 'chunk-%02d.glb' % n
            part.export(os.path.join(pkg, name))
            hit = trimesh.util.concatenate(wall_boxes(part))
            hname = 'hit-%02d.glb' % n
            hit.export(os.path.join(pkg, hname))
            for tri in part.faces[::2]:
                pts = part.vertices[list(tri)]
                walls.append((pts[0].tolist(), pts[2].tolist()))
            chunks.append({
                'file': name, 'hit': hname,
                'tris': int(len(part.faces)),
                'bounds': [[round(float(x), 3) for x in part.bounds[0]],
                           [round(float(x), 3) for x in part.bounds[1]]],
                'bytes': os.path.getsize(os.path.join(pkg, name)),
                'hit_bytes': os.path.getsize(os.path.join(pkg, hname)),
            })
    else:
        dense = load_mesh(out)
        if dense:
            files, parts = dense
            kind = 'mesh'
            for f, part in zip(files, parts):
                name = os.path.basename(f)
                dst = os.path.join(pkg, name)
                with open(f, 'rb') as src, open(dst, 'wb') as d:
                    d.write(src.read())
                hit = trimesh.util.concatenate(wall_boxes(part))
                hname = name.replace('chunk', 'hit')
                hit.export(os.path.join(pkg, hname))
                chunks.append({
                    'file': name, 'hit': hname,
                    'tris': int(len(part.faces)),
                    'bounds': [[round(float(x), 3) for x in part.bounds[0]],
                               [round(float(x), 3) for x in part.bounds[1]]],
                    'bytes': os.path.getsize(dst),
                    'hit_bytes': os.path.getsize(os.path.join(pkg, hname)),
                })
            walls = []

    if not chunks:
        print('nothing to pack')
        return

    lo = np.min([c['bounds'][0] for c in chunks], axis=0)
    hi = np.max([c['bounds'][1] for c in chunks], axis=0)
    preview(path_pts, walls, [lo.tolist(), hi.tolist()], os.path.join(pkg, 'preview.png'),
            [c['bounds'] for c in chunks])

    manifest = {
        'format': 'sikka-street-package',
        'version': 1,
        'session': session,
        'kind': kind,
        'units': 'metres (estimated from the photos)',
        'up_axis': 'Y',
        'origin': 'middle of the camera path',
        'bounds': [[round(float(x), 3) for x in lo], [round(float(x), 3) for x in hi]],
        'chunks': chunks,
        'camera_path': [[round(float(x), 3) for x in p] for p in path_pts],
        'files': ['manifest.json', 'preview.png', 'README.md'],
        'generated_at': datetime.datetime.utcnow().isoformat() + 'Z',
    }
    with open(os.path.join(pkg, 'manifest.json'), 'w') as f:
        json.dump(manifest, f, indent=1)
    with open(os.path.join(pkg, 'README.md'), 'w') as f:
        f.write(README)

    total = sum(c['bytes'] for c in chunks)
    print('package %s: %d chunks, %d tris, %.1f MB visible' % (kind, len(chunks), sum(c['tris'] for c in chunks), total / 1e6))


if __name__ == '__main__':
    main()
