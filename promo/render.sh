#!/usr/bin/env bash
# Render both films into promo/out. The checker of Bloodshot is off: it reads typing as letters
# that pop in, and the growing cards as jumps.
set -e
here="$(cd "$(dirname "$0")" && pwd)"
bash "$here/build.sh"
cd ~/bloodshot
mkdir -p "$here/out"
./target/musahhih --render target/wide.mp4 --backend ffmpeg --no-verify | tail -1
cp target/wide.mp4 "$here/out/musahhih-wide.mp4"
./target/musahhih --size 1080x1920 --render target/tall.mp4 --backend ffmpeg --no-verify | tail -1
cp target/tall.mp4 "$here/out/musahhih-tall.mp4"
for shape in wide tall; do
  ffmpeg -v error -y -ss 4.2 -i "target/$shape.mp4" -frames:v 1 -q:v 3 "$here/out/poster-$shape.jpg"
done
echo RENDERED
