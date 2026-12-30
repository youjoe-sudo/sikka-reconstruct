#!/usr/bin/env python3
"""Download one session's frames from the public bucket path.

The app writes <session>/manifest.json next to the frames; we read it to learn
the file names, then fetch each frame from the public object URL. No secrets.
"""
import json
import os
import sys
import urllib.request

URL = os.environ['SUPABASE_URL'].rstrip('/')
BUCKET = os.environ.get('BUCKET', 'sikka-sessions')


def get(path):
    with urllib.request.urlopen(f'{URL}/storage/v1/object/public/{BUCKET}/{path}', timeout=120) as r:
        return r.read()


def main():
    if len(sys.argv) < 3:
        sys.exit('usage: fetch_frames.py <session_id> <out_dir>')
    session, out = sys.argv[1], sys.argv[2]
    os.makedirs(out, exist_ok=True)

    manifest = json.loads(get(f'{session}/manifest.json'))
    frames = manifest.get('frames') or []
    if not frames:
        sys.exit(f'manifest for {session} lists no frames')

    for f in frames:
        name = f['file'] if isinstance(f, dict) else f
        with open(os.path.join(out, os.path.basename(name)), 'wb') as fh:
            fh.write(get(f'{session}/{os.path.basename(name)}'))
    print(f'downloaded {len(frames)} frames for session {session}')


if __name__ == '__main__':
    main()
