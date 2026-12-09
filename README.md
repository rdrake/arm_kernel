# ARM Assembly Kernel for Jupyter

A Jupyter kernel that assembles each cell as 32-bit ARM code (with
[keystone](https://www.keystone-engine.org/)), runs it on an emulated CPU
(with [unicorn](https://www.unicorn-engine.org/)) and shows the registers,
flags, stack or memory afterwards. The CPU keeps its state from cell to cell.

This is a maintained fork of Samuel Alarco Cantos's
[arm_kernel](https://github.com/SamuelAl/arm_kernel), whose last release was
1.1.0 in April 2023. [CHANGELOG.md](CHANGELOG.md) lists what the fork changed.

## Install

```console
pip install git+https://github.com/rdrake/arm_kernel
```

This installs the `ARM` kernelspec (name `arm`) along with the package; no
separate step is needed.

keystone-engine's last release (0.9.2, 2020) has wheels for x86 Linux,
Windows and Intel macOS only. Elsewhere, pip builds it from source, which needs
`cmake` and a C++ compiler:

- On aarch64 Linux (a Raspberry Pi, say) the build works. uv refuses the wheel
  it produces, because its `manylinux1_aarch64` tag doesn't exist: install
  with pip, or retag the wheel with
  `wheel tags --remove --platform-tag linux_aarch64`.
- On Apple silicon the build works, but keystone then fails to import on
  Python 3.12 and later (it looks for its library through `distutils`).

## Use

A cell is ARM assembly. `>>> show` lines display part of the CPU state after
the cell has run:

```
mov r0, #10
add r1, r0, #5
>>> show registers[0-1]
```

| View | Shows |
| --- | --- |
| `registers[0-3,sp]` | registers: numbers, ranges, names or globs; `!glob` removes (default: r0 to r12) |
| `flags` or `nzcv` | the N, Z, C and V flags |
| `stack` | the stack, from its bottom to `sp` |
| `mem[label]`, `memw`, `memh`, `memb` | a memory item, in words, half-words or bytes |
| `disassembly` or `disasm` | the cell's machine code, disassembled |

Add `as hex`, `as bin` or `as char` to format the values, as in
`>>> show registers[0-2] as hex`.

A cell that starts with `__config__` declares memory items in YAML. Their labels
can then be loaded with `ldr r0, =label`:

```
__config__
memory:
  items:
    numbers:
      type: word      # word, hword, byte, int, string, or space (with size)
      content: [1, 2, 3]
      access: rw      # rw or ro
```

A cell that starts with `__subroutine:<label>__` assembles a subroutine that
later cells can call with `bl <label>`:

```
__subroutine:double__
double:
    add r0, r0, r0
    bx lr
```

An assembler or emulator error fails the cell, as an exception does in Python.

The [examples](examples) are notebooks to start from.

## Develop

With [uv](https://docs.astral.sh/uv/) on x86-64 Linux:

```console
uv sync
uv run pytest
uv run ruff check . && uv run ruff format --check . && uv run ty check
```

On aarch64 Linux, build and retag keystone first, as the CI workflow does.
The tests include running the kernel through Jupyter and running every
example notebook. CI runs them on Python 3.11 and 3.14 (x86-64) and 3.13
(aarch64), and checks the wheel ships the kernelspec.

## License

GPL-3.0, as the original: see [LICENSE](LICENSE).
