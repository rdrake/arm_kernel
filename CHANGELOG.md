# Changelog

## 2.1.0 (2026-12-09)

Added:
- An assembler error names the cell's line it is on, and quotes it.
- A cell still running after 5 seconds fails ("an endless loop?"); it used to
  stop silently where it was. Emulator errors name the faulting instruction.
- `>>> show trace`: each instruction the cell ran, with the registers it changed.
- `svc #0` system calls: `write` (4) to stdout or stderr, and `exit` (1).
- The registers view highlights the registers the cell changed.

## 2.0.0 (2026-12-09)

First release of this fork, modified from
[SamuelAl/arm_kernel](https://github.com/SamuelAl/arm_kernel) 1.1.0.

Changed:
- An assembler, emulator or view error fails the cell (an `error` reply and
  output), so "Run All" and `nbconvert --execute` stop on it. It used to show as
  an ordinary output of a successful cell.
- Installing the package installs the kernelspec (still named `arm`):
  `python -m arm_kernel.install` is gone.
- unicorn 2.1 or later (2.0 imports `distutils`, gone from Python 3.12).
- `language_info` describes ARM assembly (`.s`, `text/x-armasm`), not text.

Fixed:
- A crash of the kernel after keystone warned (on a register list out of
  order, for one): each cell gets a new assembler.
- `>>> show flags` failed with bitstring 4.
- Only the first `>>> show` line of a cell was displayed.
- A silent execution did nothing; it now runs without output.
- A subroutine calling an earlier one jumped to the wrong address: subroutines
  are assembled where they are placed.
- An item after one of an odd size (a string) wasn't word-aligned.
- A `space` memory item raised an `AttributeError`.
- `#10` and `#100` on the same line: the second became `#0xa0`.
- Negative decimal immediates were read as hex (`#-10` was -16).
- A memory view of an item whose size isn't a multiple of 4 dropped its last
  bytes.
- A `__config__` cell without content raised an `IndexError`.
- An unknown view showed `None`; it is an error now.
- Characters in `as char` views and subroutine labels weren't HTML-escaped;
  tables had a stray `<tr`.

Removed:
- Debug prints and tracing hooks, the workaround for a first-`LDR` bug that
  unicorn 2.1 doesn't have, and the zero-fill of memory unicorn already zeroes.
- The register code adapted from iasm: the kernel reads the ARM core registers
  (r0 to r12, sp, lr, pc, cpsr) directly, so unicorn 2.1 no longer warns about
  registers it doesn't implement.
- bitstring (no longer used); Docker, JupyterHub and shell scripts; the
  build hook that imported the package (and so keystone) at build time.

Tooling:
- Python 3.11 or later. src layout, built with uv_build; uv.lock.
- ruff with every rule set (a few documented exceptions), ty for types, and
  Dependabot for the actions and the lockfile.

Added:
- Tests of the kernel through Jupyter and of every example notebook, ruff, and
  CI on x86-64 and aarch64 Linux.
