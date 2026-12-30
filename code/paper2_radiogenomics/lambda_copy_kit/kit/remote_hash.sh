#!/usr/bin/env bash
# On the instance (started detached by copykit.py): SHA-256 of the regular files of one tier, read as bytes only.
# Output in ~/copy: tier<N>.sha.tmp (sha256sum format), tier<N>.sha.err, tier<N>.sha.rc (exit code), tier<N>.sha.pid.
#   bash remote_hash.sh <N>
n="${1:?tier}"
echo $$ > ~/copy/tier"$n".sha.pid
cd ~/amel-filesystem || { echo 1 > ~/copy/tier"$n".sha.rc; exit 1; }
xargs -0 -r -P 4 -n 64 sha256sum -- < ~/copy/tier"$n".reg > ~/copy/tier"$n".sha.tmp 2> ~/copy/tier"$n".sha.err
echo $? > ~/copy/tier"$n".sha.rc
