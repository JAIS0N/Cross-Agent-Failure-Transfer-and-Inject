"""Corrected v2 (exploratory side comparison in Step C, Prof. Hailu, Dec 6).

Frozen v2 (cause.py) treats "disk full" as one global disk: the cause is
named "*", so it applies to every write, and a successful write anywhere
retires it. With several storage volumes that is wrong: a write that works
in /scratch says nothing about the full volume mounted at /out.

The correction tracks "disk full" per storage volume: the cause is named by
the volume (mount point) of the file whose write failed; it applies only to
writes on that volume, and only a success on that volume retires it.
Everything else is v2 unchanged: these functions defer to cause.py.

`volume_of(path)` comes from the world: the real sandbox reports the mount
point; the simulator has one disk, so it returns "*" and the corrected
version behaves exactly like v2 there.
"""
from __future__ import annotations

from dataclasses import replace

from .cause import Cause, applies, cause_of, classify


def single_disk(_path) -> str:
    return "*"


def cause_of_v(tool: str, args: dict, error_class: str, volume_of=single_disk) -> Cause | None:
    c = cause_of(tool, args, error_class)
    if c is not None and c.kind == "disk":
        c = replace(c, name=volume_of(args["path"]))
    return c


def applies_v(cause: Cause, tool: str, args: dict, volume_of=single_disk) -> bool:
    if not applies(cause, tool, args):
        return False
    if cause.kind == "disk" and cause.name != "*":
        return volume_of(args["path"]) == cause.name
    return True


def same_cause_success_v(cause: Cause, tool: str, args: dict, volume_of=single_disk) -> bool:
    if classify(cause.error_class) != "environment":
        return False
    return applies_v(cause, tool, args, volume_of)
