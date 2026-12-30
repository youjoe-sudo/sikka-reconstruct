#!/usr/bin/env python3
"""A quick street ribbon from the sparse model: the path the photos were taken
along, widened by how far the points spread out from it.

Writes <out>/ribbon.json  {verts:[[x,y,z]...], faces:[[a,b,c]...], path:[...]}
Nothing here is a real surface: it is a stand-in so the place can be seen at
once, seconds after the photos land.
"""
import json
import math
import os
import struct
import sys


def read_points(path):
    pts = []
    with open(path, 'rb') as f:
        (n,) = struct.unpack('<Q', f.read(8))
        for _ in range(n):
            pid, x, y, z, r, g, b, err, track = struct.unpack('<Q3d3BdQ', f.read(51))
            f.read(8 * track)
            pts.append((x, y, z))
    return pts


def read_cams(path):
    cams = []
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
            (npts,) = struct.unpack('<Q', f.read(8))
            f.read(24 * npts)
            r = [
                [1 - 2 * (qy * qy + qz * qz), 2 * (qx * qy - qz * qw), 2 * (qx * qz + qy * qw)],
                [2 * (qx * qy + qz * qw), 1 - 2 * (qx * qx + qz * qz), 2 * (qy * qz - qx * qw)],
                [2 * (qx * qz - qy * qw), 2 * (qy * qz + qx * qw), 1 - 2 * (qx * qx + qy * qy)],
            ]
            c = [
                -(r[0][0] * tx + r[1][0] * ty + r[2][0] * tz),
                -(r[0][1] * tx + r[1][1] * ty + r[2][1] * tz),
                -(r[0][2] * tx + r[1][2] * ty + r[2][2] * tz),
            ]
            up = [r[0][1], r[1][1], r[2][1]]
            cams.append((name.decode('utf-8', 'replace'), c, up))
    cams.sort(key=lambda c: c[0])
    return cams


def sub(a, b):
    return [a[0] - b[0], a[1] - b[1], a[2] - b[2]]


def norm(v):
    l = math.sqrt(v[0] ** 2 + v[1] ** 2 + v[2] ** 2) or 1.0
    return [v[0] / l, v[1] / l, v[2] / l]


def cross(a, b):
    return [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]]


def median(xs):
    xs = sorted(xs)
    return xs[len(xs) // 2] if xs else 0.0


def dist_to_segment(p, a, b):
    ab = sub(b, a)
    ap = sub(p, a)
    denom = ab[0] ** 2 + ab[1] ** 2 + ab[2] ** 2
    t = 0.0 if denom == 0 else max(0.0, min(1.0, (ap[0] * ab[0] + ap[1] * ab[1] + ap[2] * ab[2]) / denom))
    q = [a[0] + ab[0] * t, a[1] + ab[1] * t, a[2] + ab[2] * t]
    d = sub(p, q)
    return math.sqrt(d[0] ** 2 + d[1] ** 2 + d[2] ** 2)


def main():
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    src, out = sys.argv[1], sys.argv[2]
    os.makedirs(out, exist_ok=True)

    pts = read_points(os.path.join(src, 'points3D.bin'))
    cams = read_cams(os.path.join(src, 'images.bin'))
    if len(cams) < 2:
        print('not enough cameras for a ribbon')
        return

    path = [c[1] for c in cams]
    up = norm([sum(c[2][i] for c in cams) for i in range(3)])

    # how far do the points sit from the walking line?
    dists = []
    for p in pts[:: max(1, len(pts) // 400)]:
        d = min(dist_to_segment(p, path[i], path[i + 1]) for i in range(len(path) - 1))
        dists.append(d)
    width = max(median(dists) * 1.2, 1e-3)
    print('points', len(pts), 'cams', len(cams), 'ribbon width', round(width, 3))

    verts, faces = [], []
    for i, p in enumerate(path):
        if i < len(path) - 1:
            d = norm(sub(path[i + 1], p))
        else:
            d = norm(sub(p, path[i - 1]))
        lat = norm(cross(d, up))
        # sit a little under the camera line so it reads as the ground of the walk
        drop = width * 0.15
        base = [p[0] - up[0] * drop, p[1] - up[1] * drop, p[2] - up[2] * drop]
        verts.append([base[0] + lat[0] * width / 2, base[1] + lat[1] * width / 2, base[2] + lat[2] * width / 2])
        verts.append([base[0] - lat[0] * width / 2, base[1] - lat[1] * width / 2, base[2] - lat[2] * width / 2])
    for i in range(len(path) - 1):
        a, b = i * 2, i * 2 + 1
        c, d = (i + 1) * 2, (i + 1) * 2 + 1
        faces.append([a, b, d])
        faces.append([a, d, c])

    data = {
        'kind': 'ribbon',
        'width': round(width, 3),
        'verts': [[round(v, 3) for v in p] for p in verts],
        'faces': faces,
        'path': [[round(v, 3) for v in p] for p in path],
    }
    with open(os.path.join(out, 'ribbon.json'), 'w') as f:
        json.dump(data, f)
    print('ribbon quads', len(faces) // 2, 'bytes', os.path.getsize(os.path.join(out, 'ribbon.json')))


if __name__ == '__main__':
    main()
