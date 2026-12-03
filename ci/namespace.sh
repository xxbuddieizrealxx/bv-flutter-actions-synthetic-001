#!/bin/bash
set -euo pipefail
exec 4>&1
exec >/dev/null 2>&1
source ci/observe.sh
root=$1 mode=$2 input=$3
printf "done namespace-create\n" >&4
obs_begin namespace-loopback
# Flutter's harness can use local sockets. Only its private loopback exists.
test "$(ip -o link show | awk -F': ' '{print $2}')" = lo
test -z "$(ip route show default)"
ip link set dev lo up
obs_begin namespace-propagation
mount --make-rprivate /
obs_begin namespace-root
mount -t tmpfs -o size=16m,mode=0755 tmpfs "$root"
obs_begin namespace-layout
mkdir -p "$root"/{usr,etc,proc,dev,input,work}
for dir in bin sbin lib lib64; do ln -s "/usr/$dir" "$root/$dir"; done
obs_begin mount-host-tools
mount --bind /usr "$root/usr"
mount -o remount,bind,ro "$root/usr"
obs_begin mount-proc
mount -t proc -o ro,nosuid,nodev,noexec proc "$root/proc"
obs_begin mount-devices
for entry in null zero random urandom; do
  touch "$root/dev/$entry"
  mount --bind "/dev/$entry" "$root/dev/$entry"
done
printf 'fixture:x:65534:65534:fixture:/work:/bin/bash\n' > "$root/etc/passwd"
printf 'fixture:x:65534:\n' > "$root/etc/group"
obs_begin mount-readonly-input
mount --bind "$input" "$root/input"
mount -o remount,bind,ro "$root/input"
obs_begin mount-writable-work
if [[ "$mode" == runtime ]]; then
  mount -t tmpfs -o size=256m,mode=0700,uid=65534,gid=65534,nosuid,nodev tmpfs "$root/work"
  entry=(/usr/bin/bash /input/flutter-proof.sh)
else
  mount --bind "$4" "$root/work"
  entry=(/usr/bin/bash /input/build.sh)
fi
obs_begin seal-root-mount
ln -s /work/tmp "$root/tmp"
mount -o remount,ro "$root"
obs_begin enter-unprivileged-chroot
exec chroot --userspec=65534:65534 --groups=65534 "$root" /usr/bin/env -i   PATH=/usr/bin:/bin HOME=/work TMPDIR=/work LANG=C.UTF-8   /usr/bin/setpriv --no-new-privs -- "${entry[@]}"

