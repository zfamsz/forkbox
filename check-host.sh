#!/usr/bin/env bash
# check-host.sh — cek kesiapan host buat Virtax. READ-ONLY: tidak install,
# tidak ubah apa pun, tidak butuh root. Jalankan: bash check-host.sh
# Keluar 0 bila /dev/kvm siap; 1 bila /dev/kvm tidak ada/tidak bisa diakses.
# Hal lain (disk/RAM/kernel) dilaporkan apa adanya buat dinilai manusia,
# karena syarat minimum resmi Virtax belum terverifikasi dari dokumentasi.

set -u

fail=0

echo "== Host check $(date '+%Y-%m-%d %H:%M:%S %Z') =="
echo "hostname : $(hostname 2>/dev/null || echo tidak-diketahui)"
echo "user     : $(id -un 2>/dev/null || echo tidak-diketahui) (uid $(id -u 2>/dev/null || echo '?'))"
if [ -r /etc/os-release ]; then
  # shellcheck disable=SC1091
  . /etc/os-release
  echo "os       : ${PRETTY_NAME:-tidak-diketahui}"
fi
echo "kernel   : $(uname -r) ($(uname -m))"

echo
echo "-- /dev/kvm --"
if [ -e /dev/kvm ]; then
  ls -l /dev/kvm
  if [ -r /dev/kvm ] && [ -w /dev/kvm ]; then
    echo "kvm      : ADA dan bisa dibaca/ditulis user ini"
  else
    echo "kvm      : ADA tapi TIDAK bisa dibaca/ditulis user ini"
    fail=1
  fi
else
  echo "kvm      : TIDAK ADA /dev/kvm"
  fail=1
fi

echo
echo "-- CPU --"
echo "vCPU     : $(nproc 2>/dev/null || echo tidak-diketahui)"
if [ -r /proc/cpuinfo ]; then
  flags=$(grep -m1 '^flags' /proc/cpuinfo || true)
  case " $flags " in
    *" vmx "*) echo "virt flag: vmx (Intel VT-x)" ;;
    *" svm "*) echo "virt flag: svm (AMD-V)" ;;
    *) echo "virt flag: vmx/svm tidak terlihat di /proc/cpuinfo (wajar di sebagian VM; /dev/kvm di atas yang menentukan)" ;;
  esac
  grep -m1 'model name' /proc/cpuinfo || true
fi

echo
echo "-- RAM --"
if command -v free >/dev/null 2>&1; then
  free -h
elif [ -r /proc/meminfo ]; then
  grep -E '^(MemTotal|MemAvailable|SwapTotal):' /proc/meminfo
else
  echo "RAM      : tidak bisa dibaca"
fi

echo
echo "-- Disk (filesystem kerja + root) --"
df -h . / 2>/dev/null || df -h

echo
echo "-- Lain-lain --"
if command -v systemctl >/dev/null 2>&1; then
  echo "systemd  : ada ($(systemctl --version 2>/dev/null | head -n1))"
else
  echo "systemd  : tidak ketemu di PATH"
fi
echo "uptime   : $(uptime 2>/dev/null || echo tidak-diketahui)"

echo
if [ "$fail" -eq 0 ]; then
  echo "HASIL: /dev/kvm siap. Nilai disk/RAM/kernel di atas terhadap syarat"
  echo "resmi Virtax sebelum install. Script ini tidak membuktikan Virtax jalan."
else
  echo "HASIL: /dev/kvm TIDAK siap — STOP, jangan install. Simpan output ini"
  echo "before continuing."
fi

exit "$fail"
