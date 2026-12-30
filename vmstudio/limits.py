"""Limits guard: refuse VM sizes that would starve the host."""

import os
import shutil
from dataclasses import dataclass, field
from typing import Dict, List, Tuple

MIN_DISK_GIB = 8
RAM_RESERVE_FRACTION = 0.25
RAM_RESERVE_MIN_MIB = 2048
DISK_RESERVE_FRACTION = 0.10
PROFILES = ("light", "balanced", "performance")


@dataclass(frozen=True)
class HostInfo:
    threads: int
    ram_mib: int
    disk_free_gib: int


def max_vcpus(host: HostInfo) -> int:
    return max(1, host.threads - 1)


def max_ram_mib(host: HostInfo) -> int:
    reserve = max(host.ram_mib * RAM_RESERVE_FRACTION, RAM_RESERVE_MIN_MIB)
    return max(0, int(host.ram_mib - reserve))


def max_disk_gib(host: HostInfo) -> int:
    return max(0, int(host.disk_free_gib * (1 - DISK_RESERVE_FRACTION)))


@dataclass(frozen=True)
class Refusal:
    key: str  # i18n key
    params: Dict[str, int] = field(default_factory=dict)


@dataclass(frozen=True)
class LimitsResult:
    refusals: Tuple[Refusal, ...]

    @property
    def ok(self) -> bool:
        return not self.refusals

    def messages(self, lang: str = "en") -> List[str]:
        from .i18n import t
        return [t(r.key, lang, **r.params) for r in self.refusals]


def check_request(vcpus: int, ram_mib: int, disk_gib: int, host: HostInfo) -> LimitsResult:
    out: List[Refusal] = []
    mv = max_vcpus(host)
    if vcpus > mv:
        out.append(Refusal("limits.vcpus_over",
                           {"value": vcpus, "max": mv, "threads": host.threads}))
    mr = max_ram_mib(host)
    if mr < 1:
        out.append(Refusal("limits.ram_no_host",
                           {"value": ram_mib, "host": host.ram_mib,
                            "reserve": RAM_RESERVE_MIN_MIB}))
    elif ram_mib > mr:
        out.append(Refusal("limits.ram_over",
                           {"value": ram_mib, "max": mr, "host": host.ram_mib}))
    md = max_disk_gib(host)
    if md < MIN_DISK_GIB:
        out.append(Refusal("limits.disk_no_host",
                           {"value": disk_gib, "free": host.disk_free_gib,
                            "min": MIN_DISK_GIB}))
    elif disk_gib < MIN_DISK_GIB:
        out.append(Refusal("limits.disk_under",
                           {"value": disk_gib, "min": MIN_DISK_GIB}))
    elif disk_gib > md:
        out.append(Refusal("limits.disk_over",
                           {"value": disk_gib, "max": md, "free": host.disk_free_gib}))
    return LimitsResult(tuple(out))


def suggest(profile: str, host: HostInfo) -> Dict[str, int]:
    """Suggested vcpus/ram_mib/disk_gib for a profile, clamped to host caps."""
    if profile not in PROFILES:
        raise ValueError("unknown profile: %s" % profile)
    mv, mr, md = max_vcpus(host), max_ram_mib(host), max_disk_gib(host)
    if profile == "light":
        want = (1, 1024, 16)
    elif profile == "balanced":
        want = (max(1, host.threads // 2), max(2048, mr // 2), 32)
    else:
        want = (mv, mr * 3 // 4, 64)
    return {
        "vcpus": max(1, min(want[0], mv)),
        "ram_mib": max(1, min(want[1], mr)),
        "disk_gib": max(MIN_DISK_GIB, min(want[2], md)),
    }


def read_host_info(meminfo_path: str = "/proc/meminfo", disk_path: str = "/",
                   cpu_count=os.cpu_count, disk_usage=shutil.disk_usage) -> HostInfo:
    ram_kib = 0
    with open(meminfo_path, encoding="ascii", errors="replace") as f:
        for line in f:
            if line.startswith("MemTotal:"):
                ram_kib = int(line.split()[1])
                break
    if ram_kib <= 0:
        raise ValueError("MemTotal not found in %s" % meminfo_path)
    free = disk_usage(disk_path).free
    return HostInfo(threads=cpu_count() or 1, ram_mib=ram_kib // 1024,
                    disk_free_gib=free // (1024 ** 3))
