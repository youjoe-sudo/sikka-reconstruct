#!/usr/bin/env python3
"""Cap the frame count and downscale, with a plain reason instead of a full disk."""
import os
import shutil
import subprocess
import sys

LIMIT_BYTES = 4 * 1024 ** 3  # keep well inside the 14 GB runner disk
EXTS = ('.jpg', '.jpeg', '.png', '.webp')


def resizer():
    for name in ('mogrify', 'magick'):
        path = shutil.which(name)
        if path:
            return path
    return None


def main():
    if len(sys.argv) < 5:
        sys.exit('usage: prepare.py <src_dir> <dst_dir> <max_images> <max_size>')
    src, dst, max_images, max_size = sys.argv[1], sys.argv[2], int(sys.argv[3]), int(sys.argv[4])
    os.makedirs(dst, exist_ok=True)

    names = sorted(n for n in os.listdir(src) if n.lower().endswith(EXTS))
    if not names:
        sys.exit(f'no images found in {src}')
    keep = names[:max_images]
    if len(names) > len(keep):
        print(f'note: {len(names)} frames found, using the first {len(keep)}')

    for n in keep:
        shutil.copy2(os.path.join(src, n), os.path.join(dst, n))

    tool = resizer()
    if not tool:
        print('::warning::ImageMagick is not on this runner, frames stay at full size')
    else:
        files = [os.path.join(dst, n) for n in os.listdir(dst)]
        for i in range(0, len(files), 20):
            subprocess.run([tool, '-resize', f'{max_size}x{max_size}>', '-quality', '90', *files[i:i + 20]],
                           check=False)

    total = sum(os.path.getsize(os.path.join(dst, n)) for n in os.listdir(dst))
    print(f'prepared {len(os.listdir(dst))} frames, {total / 1024 ** 2:.0f} MB')
    if total > LIMIT_BYTES:
        sys.exit(f'the frames are {total / 1024 ** 3:.1f} GB after downscaling, which will not fit the runner disk. '
                 f'Lower max_images or max_size and run again.')


if __name__ == '__main__':
    main()
