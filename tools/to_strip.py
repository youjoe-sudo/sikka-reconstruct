#!/usr/bin/env python3
"""A textured strip of the street: the photos themselves, projected onto a band
that follows the path the photos were taken along.

usage: to_strip.py <sparse/0 dir> <images dir> <out dir>
Writes <out>/strip.glb and <out>/strip.json
"""
import json
import math
import os
import re
import struct
import sys

import numpy as np
from PIL import Image
import trimesh

PARAMS = {0: ('SIMPLE_PINHOLE', 3), 1: ('PINHOLE', 4), 2: ('SIMPLE_RADIAL', 4),
          3: ('RADIAL', 5), 4: ('OPENCV', 8)}


def read_cameras(path):
    out = {}
    with open(path, 'rb') as f:
        (n,) = struct.unpack('<Q', f.read(8))
        for _ in range(n):
            cid, model, w, h = struct.unpack('<IiQQ', f.read(24))
            count = PARAMS.get(model, ('?', 4))[1]
            p = struct.unpack('<' + 'd' * count, f.read(8 * count))
            if model in (0, 2, 3):
                fx = fy = p[0]
                cx, cy = p[1], p[2]
            else:
                fx, fy, cx, cy = p[0], p[1], p[2], p[3]
            out[cid] = {'w': w, 'h': h, 'fx': fx, 'fy': fy, 'cx': cx, 'cy': cy}
    return out


def read_images(path):
    imgs = []
    with open(path, 'rb') as f:
        (n,) = struct.unpack('<Q', f.read(8))
        for _ in range(n):
            iid, qw, qx, qy, qz, tx, ty, tz, cid = struct.unpack('<I4d3dI', f.read(64))
            name = b''
            while True:
                c = f.read(1)
                if not c or c == b'\x00':
                    break
                name += c
            (np2d,) = struct.unpack('<Q', f.read(8))
            f.read(24 * np2d)
            r = np.array([
                [1 - 2 * (qy * qy + qz * qz), 2 * (qx * qy - qz * qw), 2 * (qx * qz + qy * qw)],
                [2 * (qx * qy + qz * qw), 1 - 2 * (qx * qx + qz * qz), 2 * (qy * qz - qx * qw)],
                [2 * (qx * qz - qy * qw), 2 * (qy * qz + qx * qw), 1 - 2 * (qx * qx + qy * qy)],
            ])
            t = np.array([tx, ty, tz])
            centre = -r.T @ t
            imgs.append({'name': name.decode('utf-8', 'replace'), 'R': r, 't': t,
                         'c': centre, 'cam': cid})
    imgs.sort(key=lambda i: [int(t) if t.isdigit() else t for t in re.split(r'(\d+)', i['name'])])
    return imgs


def norm(v):
    n = np.linalg.norm(v) or 1.0
    return v / n


def main():
    if len(sys.argv) < 4:
        sys.exit(__doc__)
    src, imgdir, out = sys.argv[1], sys.argv[2], sys.argv[3]
    os.makedirs(out, exist_ok=True)

    cams = read_cameras(os.path.join(src, 'cameras.bin'))
    imgs = read_images(os.path.join(src, 'images.bin'))
    if len(imgs) < 2:
        print('not enough cameras')
        return

    path = [i['c'] for i in imgs]
    steps = [float(np.linalg.norm(path[k + 1] - path[k])) for k in range(len(path) - 1)]
    steps.sort()
    width = max(steps[len(steps) // 2] * 2.5, 1e-3)

    up = norm(np.sum([i['R'][:, 1] for i in imgs], axis=0))

    verts, uvs, faces, atlas_parts, atlas_pos = [], [], [], [], {}
    atlas_w, atlas_h = 2048, 2048
    cursor = [0, 0, 0]  # x, y, row height

    def place(img, box):
        x0, y0, x1, y1 = [int(round(v)) for v in box]
        x0, y0 = max(0, x0), max(0, y0)
        x1, y1 = min(img.width, x1), min(img.height, y1)
        if x1 - x0 < 8 or y1 - y0 < 8:
            return None
        piece = img.crop((x0, y0, x1, y1))
        # keep every piece small enough to pack: a wall seen at a sharp angle
        # would otherwise ask for a taller crop than the atlas has rows
        scale = min(1.0, 420.0 / max(piece.width, piece.height))
        if scale < 1.0:
            piece = piece.resize((max(1, int(piece.width * scale)), max(1, int(piece.height * scale))))
        w, h = piece.width, piece.height
        if cursor[0] + w > atlas_w:
            cursor[0] = 0
            cursor[1] += cursor[2]
            cursor[2] = 0
        if cursor[1] + h > atlas_h:
            return None
        pos = (cursor[0], cursor[1], w, h)
        cursor[0] += w
        cursor[2] = max(cursor[2], h)
        atlas_parts.append((piece, pos))
        return {'x0': x0, 'y0': y0, 'x1': x1, 'y1': y1, 'px': pos[0], 'py': pos[1],
                'sx': scale, 'sy': scale}

    used = 0
    skips = {'no_cam': 0, 'no_photo': 0, 'behind': 0, 'crop': 0, 'small': 0}
    for k in range(len(path) - 1):
        a, b = path[k], path[k + 1]
        mid = (a + b) / 2
        # the camera at the start of the segment looks along it, so the whole
        # piece sits in front of the lens
        cam_i = imgs[k]
        K = cams.get(cam_i['cam'])
        if not K:
            skips['no_cam'] += 1
            continue
        fp = os.path.join(imgdir, cam_i['name'])
        if not os.path.exists(fp):
            skips['no_photo'] += 1
            continue
        photo = Image.open(fp).convert('RGB')
        photo.thumbnail((1200, 1200))

        d = norm(b - a)
        lat = norm(np.cross(d, up))
        drop = width * 0.15
        height = width * 1.2
        quads = []
        for side in (1.0, -1.0):
            ba = a + lat * side * width / 2 - up * drop
            bb = b + lat * side * width / 2 - up * drop
            quads.append([ba, bb, bb + up * height, ba + up * height])

        R, t = cam_i['R'], cam_i['t']
        for quad in quads:
          pix = []
          ok = True
          for v in quad:
            Xc = R @ v + t
            if Xc[2] <= 0.05:
                Xc = np.array([Xc[0], Xc[1], 0.05])
            u = K['fx'] * Xc[0] / Xc[2] + K['cx']
            vv = K['fy'] * Xc[1] / Xc[2] + K['cy']
            pix.append((u * photo.width / K['w'], vv * photo.height / K['h']))
          if not ok:
            skips['behind'] += 1
            continue
          xs = [p[0] for p in pix]
          ys = [p[1] for p in pix]
          box = (min(xs) - 6, min(ys) - 6, max(xs) + 6, max(ys) + 6)
          placed = place(photo, box)
          if not placed:
            skips['crop'] += 1
            continue
          base = len(verts)
          for v, (u, vv) in zip(quad, pix):
            verts.append([float(v[0]), float(v[1]), float(v[2])])
            px = placed['px'] + (u - placed['x0']) * placed['sx']
            py = placed['py'] + (vv - placed['y0']) * placed['sy']
            uvs.append([px / atlas_w, 1.0 - py / atlas_h])
          faces.append([base, base + 1, base + 2])
          faces.append([base, base + 2, base + 3])
          used += 1

    sys.stderr.write('skips: %s\n' % skips)
    sys.stderr.write('atlas used rows: %s\n' % (cursor[1] + cursor[2]))
    if not faces:
        sys.stderr.write('no segment could be textured\n')
        return

    atlas = Image.new('RGB', (atlas_w, atlas_h), (12, 14, 18))
    for part, (x, y, w, h) in atlas_parts:
        atlas.paste(part, (x, y))
    used_h = min(atlas_h, cursor[1] + cursor[2])
    atlas = atlas.crop((0, 0, atlas_w, max(64, used_h)))

    mesh = trimesh.Trimesh(vertices=np.array(verts), faces=np.array(faces), process=False)
    mesh.visual = trimesh.visual.TextureVisuals(uv=np.array(uvs), image=atlas)
    glb = os.path.join(out, 'strip.glb')
    mesh.export(glb)
    meta = {'kind': 'strip', 'file': 'strip.glb', 'segments': used,
            'width': round(width, 3), 'atlas': [atlas.width, atlas.height],
            'bytes': os.path.getsize(glb)}
    with open(os.path.join(out, 'strip.json'), 'w') as f:
        json.dump(meta, f)
    sys.stderr.write('strip segments %d atlas %s bytes %d\n' % (used, atlas.size, meta['bytes']))
    print('strip segments', used, 'atlas', atlas.size, 'bytes', meta['bytes'])


if __name__ == '__main__':
    main()
