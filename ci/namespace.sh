#!/bin/bash
set -euo pipefail
root=$1 mode=$2 input=$3
mount --make-rprivate /
mount -t tmpfs -o size=16m,mode=0755 tmpfs "$root"
mkdir -p "$root"/{usr,etc,proc,dev,input,work}
for dir in bin sbin lib lib64; do ln -s "/usr/$dir" "$root/$dir"; done
mount --bind /usr "$root/usr"
mount -o remount,bind,ro "$root/usr"
mount -t proc -o ro,nosuid,nodev,noexec proc "$root/proc"
for entry in null zero random urandom; do
  touch "$root/dev/$entry"
  mount --bind "/dev/$entry" "$root/dev/$entry"
done
printf 'fixture:x:65534:65534:fixture:/work:/bin/bash\n' > "$root/etc/passwd"
printf 'fixture:x:65534:\n' > "$root/etc/group"
mount --bind "$input" "$root/input"
mount -o remount,bind,ro "$root/input"
if [[ "$mode" == runtime ]]; then
  mount -t tmpfs -o size=256m,mode=0700,uid=65534,gid=65534,nosuid,nodev tmpfs "$root/work"
  entry=(/usr/bin/bash /input/flutter-proof.sh)
else
  mount --bind "$4" "$root/work"
  entry=(/usr/bin/bash /input/build.sh)
fi
ln -s /work/tmp "$root/tmp"
mount -o remount,ro "$root"
exec chroot --userspec=65534:65534 --groups=65534 "$root" /usr/bin/env -i   PATH=/usr/bin:/bin HOME=/work TMPDIR=/work LANG=C.UTF-8   /usr/bin/setpriv --no-new-privs -- "${entry[@]}"

