"""Instance report: type, CPU cores, RAM, GPU, free disk on amel-filesystem and on the local disk -> reports/00_system.md"""
import os
import shutil
import subprocess

from .common import BASE, now, out, write_md


def sh(cmd):
    try:
        return subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=60).stdout.strip()
    except Exception as e:  # noqa: BLE001
        return f"({e})"


def main():
    fs = shutil.disk_usage(BASE)
    home = shutil.disk_usage(os.path.expanduser("~"))
    mem = sh("free -g | awk '/Mem:/ {print $2}'")
    cpu_model = sh("lscpu | sed -n 's/^Model name: *//p'")
    lines = ["# 0. Instance", "", f"report time: {now()}", "",
             f"- instance type (Lambda API, from the Mac): {os.environ.get('G0_INSTANCE_TYPE', 'unknown')}",
             f"- CPU: {sh('nproc --all')} cores ({cpu_model}); worker processes: {os.environ.get('G0_JOBS', '?')}",
             f"- RAM: {mem} GB",
             f"- GPU: {sh('nvidia-smi --query-gpu=name,memory.total --format=csv,noheader') or 'none'}",
             f"- amel-filesystem ({BASE}): {fs.free / 1e9:.0f} GB free of {fs.total / 1e9:.0f} GB",
             f"- local disk (home, wiped at termination): {home.free / 1e9:.0f} GB free",
             f"- OS: {sh('lsb_release -ds')}; Python: {sh('python3 --version')}",
             f"- boot time (billing starts a few minutes earlier, at launch): {sh('uptime -s')} (instance clock)"]
    write_md(out("reports/00_system.md"), lines)
    boot = sh('date -u -d "$(uptime -s)" +%s')
    out("instance_boot_time.txt").write_text(boot + "\n")


if __name__ == "__main__":
    main()
