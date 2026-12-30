#!/usr/bin/env python3
"""Turn a COLMAP sparse model into small files a phone browser can draw.

Writes <out>/points.bin (15 bytes per point: x,y,z float32 + r,g,b uint8)
and <out>/meta.json (counts, bounding box, camera centres + poses).
"""
import json
import os
import re
import struct
import sys

NUM_PARAMS = {0: 3, 1: 4, 2: 4, 3: 5, 4: 8, 5: 8, 6: 12, 7: 5, 8: 4, 9: 5, 10: 12}


def read_points(path):
    pts = []
    with open(path, 'rb') as f:
        (n,) = struct.unpack('<Q', f.read(8))
        for _ in range(n):
            pid, x, y, z, r, g, b, err, track_len = struct.unpack('<Q3d3BdQ', f.read(51))
            f.read(8 * track_len)
            pts.append((x, y, z, r, g, b))
    return pts


def read_images(path):
    cams = []
    with open(path, 'rb') as f:
        (n,) = struct.unpack('<Q', f.read(8))
        for _ in range(n):
            image_id, qw, qx, qy, qz, tx, ty, tz, camera_id = struct.unpack('<I4d3dI', f.read(64))
            name = b''
            while True:
                c = f.read(1)
                if c in (b'\x00', b''):
                    break
                name += c
            (num_points,) = struct.unpack('<Q', f.read(8))
            f.read(24 * num_points)
            # camera centre = -R^T t
            r = [
                [1 - 2 * (qy * qy + qz * qz), 2 * (qx * qy - qz * qw), 2 * (qx * qz + qy * qw)],
                [2 * (qx * qy + qz * qw), 1 - 2 * (qx * qx + qz * qz), 2 * (qy * qz - qx * qw)],
                [2 * (qx * qz - qy * qw), 2 * (qy * qz + qx * qw), 1 - 2 * (qx * qx + qy * qy)],
            ]
            cx = -(r[0][0] * tx + r[1][0] * ty + r[2][0] * tz)
            cy = -(r[0][1] * tx + r[1][1] * ty + r[2][1] * tz)
            cz = -(r[0][2] * tx + r[1][2] * ty + r[2][2] * tz)
            cams.append({'id': image_id, 'name': name.decode('utf-8', 'replace'),
                         'c': [cx, cy, cz], 'q': [qw, qx, qy, qz], 'camera': camera_id})
    cams.sort(key=lambda c: [int(t) if t.isdigit() else t for t in re.split(r'(\d+)', c['name'])])
    return cams


def read_cameras(path):
    sizes = {}
    with open(path, 'rb') as f:
        (n,) = struct.unpack('<Q', f.read(8))
        for _ in range(n):
            camera_id, model_id, width, height = struct.unpack('<IiQQ', f.read(24))
            params = NUM_PARAMS.get(model_id, 4)
            f.read(8 * params)
            sizes[camera_id] = [int(width), int(height)]
    return sizes


def main():
    if len(sys.argv) < 3:
        sys.exit('usage: to_viewer.py <sparse/0 dir> <out dir>')
    src, out = sys.argv[1], sys.argv[2]
    os.makedirs(out, exist_ok=True)

    pts = read_points(os.path.join(src, 'points3D.bin'))
    cams = read_images(os.path.join(src, 'images.bin'))
    sizes = read_cameras(os.path.join(src, 'cameras.bin'))

    with open(os.path.join(out, 'points.bin'), 'wb') as f:
        for x, y, z, r, g, b in pts:
            f.write(struct.pack('<3f3B', x, y, z, r, g, b))

    if pts:
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        zs = [p[2] for p in pts]
        bbox = [min(xs), min(ys), min(zs), max(xs), max(ys), max(zs)]
    else:
        bbox = [0, 0, 0, 0, 0, 0]

    for c in cams:
        wh = sizes.get(c['camera'])
        c['w'], c['h'] = (wh if wh else [0, 0])

    meta = {'points': len(pts), 'cameras': len(cams), 'bbox': bbox, 'views': cams}
    with open(os.path.join(out, 'meta.json'), 'w') as f:
        json.dump(meta, f)
    print(f'points {len(pts)}, cameras {len(cams)}, points.bin '
          f'{os.path.getsize(os.path.join(out, "points.bin"))} bytes')


if __name__ == '__main__':
    main()
