"""The ARM core registers the kernel shows and selects."""

import re
from dataclasses import dataclass
from fnmatch import fnmatch

import pynumparser
from unicorn import Uc, arm_const

# (name, alias): an alias also matches in patterns
CORE_REGISTERS = [(f"r{i}", None) for i in range(9)] + [
    ("r9", "sb"),
    ("r10", "sl"),
    ("r11", "fp"),
    ("r12", "ip"),
    ("sp", "r13"),
    ("lr", "r14"),
    ("pc", "r15"),
    ("cpsr", None),
]

# CPSR condition flags: name -> bit
FLAGS = {"N": 31, "Z": 30, "C": 29, "V": 28}


@dataclass
class Register:
    mu: Uc
    name: str
    alias: str | None
    const: int

    @property
    def val(self) -> int:
        return self.mu.reg_read(self.const)

    @val.setter
    def val(self, value: int) -> None:
        self.mu.reg_write(self.const, value)

    def flag(self, name: str) -> int:
        return (self.val >> FLAGS[name]) & 1

    def matches(self, pattern: str) -> bool:
        return any(n and fnmatch(n, pattern) for n in (self.name, self.alias))


def get_registers(mu: Uc) -> list[Register]:
    return [
        Register(mu, name, alias, getattr(arm_const, f"UC_ARM_REG_{name.upper()}"))
        for name, alias in CORE_REGISTERS
    ]


def select_registers(regs: list[Register], patterns: list[str]) -> list[Register]:
    """Select registers by name, in pattern order.

    A pattern is a register number or range ("0", "0-12": r0 to r12), a glob
    (fnmatch: "r1*", "sp") or a glob prefixed with "!", which removes the
    registers it matches from those selected so far.
    """
    selected = []
    for pattern in patterns:
        if re.fullmatch(r"\d+(-\d+)?", pattern):
            names = [f"r{i}" for i in pynumparser.NumberSequence().parse(pattern)]
            selected += [r for name in names for r in regs if r.matches(name) and r not in selected]
        elif pattern.startswith("!"):
            selected = [r for r in selected if not r.matches(pattern[1:])]
        else:
            selected += [r for r in regs if r not in selected and r.matches(pattern)]
    return selected
