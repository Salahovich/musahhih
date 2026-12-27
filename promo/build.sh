#!/usr/bin/env bash
# Build the film inside the "bloodshot" WSL distro. Usage: build.sh [film options]
set -e
here="$(cd "$(dirname "$0")" && pwd)"
cd ~/bloodshot
mkdir -p src/examples/promo/musahhih target/musahhih-text
cp "$here"/film/*.blood src/examples/promo/musahhih/
cp "$here"/film/*.png target/musahhih-text/
./scripts/bloodshot build musahhih
[ $# = 0 ] || ./target/musahhih "$@"
