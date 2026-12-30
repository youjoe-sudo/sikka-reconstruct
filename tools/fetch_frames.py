#!/usr/bin/env python3
"""Download one session's frames through the `sign` Edge Function.

The bucket is private. The function holds the service key inside Supabase and
returns short-lived signed URLs; the only thing this script needs is the
publishable key, which is public by design.
"""
import json
import os
import sys
import urllib.request

URL = os.environ['SUPABASE_URL'].rstrip('/')
KEY = os.environ['SUPABASE_KEY']


def main():
    if len(sys.argv) < 3:
        sys.exit('usage: fetch_frames.py <session_id> <out_dir>')
    session, out = sys.argv[1], sys.argv[2]
    os.makedirs(out, exist_ok=True)

    req = urllib.request.Request(f'{URL}/functions/v1/sign?session={session}', headers={'apikey': KEY})
    with urllib.request.urlopen(req, timeout=120) as r:
        data = json.load(r)

    frames = [f for f in data.get('frames', []) if not f['path'].endswith('manifest.json')]
    if not frames:
        sys.exit(f'the sign function returned no frames for {session}')

    for f in frames:
        with urllib.request.urlopen(f['url'], timeout=120) as r:
            body = r.read()
        with open(os.path.join(out, os.path.basename(f['path'])), 'wb') as fh:
            fh.write(body)
    print(f'downloaded {len(frames)} frames for session {session}')


if __name__ == '__main__':
    main()
