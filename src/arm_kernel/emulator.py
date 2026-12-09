"""Assembles code with keystone and runs it on a unicorn ARM CPU."""

import ctypes
import re
import threading
from collections.abc import Callable
from enum import IntEnum
from typing import NamedTuple

from capstone import CS_ARCH_ARM, CS_MODE_ARM, Cs, CsInsn
from keystone import KS_ARCH_ARM, KS_MODE_ARM, Ks
from unicorn import UC_ARCH_ARM, UC_HOOK_CODE, UC_HOOK_INTR, UC_MODE_ARM, Uc, UcError
from unicorn.arm_const import (
    UC_ARM_REG_APSR,
    UC_ARM_REG_PC,
    UC_ARM_REG_R0,
    UC_ARM_REG_R1,
    UC_ARM_REG_R2,
    UC_ARM_REG_R7,
)

from arm_kernel import registers
from arm_kernel.memory import ItemType, Memory, MemoryItem, MemoryType

ASSEMBLER_TIMEOUT = 5  # seconds; keystone can hang on some bad input
EMULATOR_TIMEOUT = 5  # seconds; stops an endless loop
TRACE_LIMIT = 500  # instructions recorded by >>> show trace

LABEL_RE = re.compile(r"^\s*([A-Za-z_.$][\w.$]*):", re.MULTILINE)

# unicorn's interrupt number for svc (QEMU's EXCP_SWI), and the Linux EABI
# system calls (number in r7) the emulator implements
INTERRUPT_SVC = 2


class Syscall(IntEnum):
    EXIT = 1
    WRITE = 4
    EXIT_GROUP = 248


STDOUT, STDERR = 1, 2


class AssemblyError(Exception):
    """keystone rejected the code; line is 1-based in the cell, if found."""

    def __init__(self, message: str, line: int | None = None, source: str = "") -> None:
        self.line = line
        self.source = source
        where = f"line {line}: " if line else ""
        super().__init__(f"{where}{message}")


class ExecutionError(Exception):
    """The CPU stopped: a fault, an unsupported system call or a time-out."""


class TraceStep(NamedTuple):
    address: int
    instruction: str
    changes: list[tuple[str, int, int]]  # register, before, after


class EmulatorState(NamedTuple):
    registers: list[registers.Register]
    memory: Memory
    analysis: dict


class Emulator:
    def __init__(self) -> None:
        self.emu = Uc(UC_ARCH_ARM, UC_MODE_ARM)
        self.cs = Cs(CS_ARCH_ARM, CS_MODE_ARM)
        self.mem = Memory(self.emu)
        self.output: list[str] = []  # written by the last run's system calls
        self._stop_reason: str | None = None
        self._trace: list[tuple[int, int, dict[str, int]]] = []

        self.registers = registers.get_registers(self.emu)
        for register in self.select_registers(["0-12"]):
            register.val = 0
        self.emu.reg_write(UC_ARM_REG_APSR, 0xFFFFFFFF)
        self.emu.hook_add(UC_HOOK_INTR, self._on_interrupt)

    def select_registers(self, patterns: list[str]) -> list[registers.Register]:
        return registers.select_registers(self.registers, patterns)

    # Assembling

    def assemble(self, code: str, address: int = 0, first_line: int = 1) -> tuple[bytes, int]:
        """Assemble code for the given address: (machine code, instruction count).

        On an error, find the line it is on (first_line is the number of the
        code's first line in the cell).
        """
        try:
            return self._assemble(code, address, self._resolve_symbol)
        except AssemblyError as err:
            raise self._locate_error(code, address, first_line) or err from None

    def _assemble(
        self, code: str, address: int, resolver: Callable[[bytes, ctypes._Pointer], bool]
    ) -> tuple[bytes, int]:
        """Run keystone.

        A new keystone for each call: one that has warned (on a register list
        out of order, say) can crash the process on its next call. It runs in a
        thread so that a hang on bad input becomes an error.
        """
        assembler = Ks(KS_ARCH_ARM, KS_MODE_ARM)
        assembler.sym_resolver = resolver
        result = []

        def run() -> None:
            try:
                result.append(assembler.asm(code, address, as_bytes=True))
            except Exception as err:  # noqa: BLE001 - re-raised in the caller's thread
                result.append(err)

        thread = threading.Thread(target=run, daemon=True)
        thread.start()
        thread.join(ASSEMBLER_TIMEOUT)
        if not result:
            raise AssemblyError("the assembler hung: check the syntax")
        if isinstance(result[0], Exception):
            raise AssemblyError(str(result[0]))
        return result[0]

    def _locate_error(self, code: str, address: int, first_line: int) -> AssemblyError | None:
        """Assemble each line alone to find the first that fails by itself.

        The cell's own labels resolve to a stand-in address, so a line that only
        refers to another line's label still assembles.
        """
        labels = set(LABEL_RE.findall(code))

        def resolver(symbol: bytes, value: ctypes._Pointer) -> bool:
            if symbol.decode() in labels:
                value[0] = address
                return True
            return self._resolve_symbol(symbol, value)

        for number, line in enumerate(code.splitlines(), start=first_line):
            try:
                self._assemble(line, address, resolver)
            except AssemblyError as err:
                return AssemblyError(str(err), number, line.strip())
        return None

    def _resolve_symbol(self, symbol: bytes, value: ctypes._Pointer) -> bool:
        """Keystone's callback: a label is the address of a memory item."""
        item = self.mem.find_item(symbol.decode())
        if item is None:
            return False
        value[0] = item[0]
        return True

    # Running

    def execute_code(self, code: str, *, trace: bool = False) -> EmulatorState:
        """Assemble and run a cell's code; trace records each instruction it runs."""
        self.output = []
        start = self.mem.codepad_address
        assembled, count = self.assemble(code, start)
        before = self._register_values()
        analysis: dict = {"disassembly": [], "changed": set(), "trace": []}

        # Valid assembly without instructions (like a comment)
        if not assembled:
            return EmulatorState(self.registers, self.mem, analysis)

        analysis["disassembly"] = list(self.cs.disasm(assembled, offset=start, count=count))
        self.mem.write_code(assembled)
        end = start + len(assembled)
        self.emu.ctl_remove_cache(start, end + 1)

        self._stop_reason = None
        self._trace = []
        hook = self.emu.hook_add(UC_HOOK_CODE, self._on_instruction) if trace else None
        try:
            self.emu.emu_start(start, end, timeout=int(EMULATOR_TIMEOUT * 1_000_000))
        except UcError as err:
            pc = self.emu.reg_read(UC_ARM_REG_PC)
            raise ExecutionError(f"{err} at {self._describe(pc)}") from err
        finally:
            if hook is not None:
                self.emu.hook_del(hook)
            analysis["trace"] = self._trace_steps()
            analysis["changed"] = {
                name for name, value in self._register_values().items() if before[name] != value
            }

        pc = self.emu.reg_read(UC_ARM_REG_PC)
        if self._stop_reason not in (None, "exit"):
            raise ExecutionError(self._stop_reason)
        if self._stop_reason is None and pc != end:
            raise ExecutionError(
                f"still running after {EMULATOR_TIMEOUT} s, at {self._describe(pc)}:"
                " an endless loop?"
            )
        return EmulatorState(self.registers, self.mem, analysis)

    def _register_values(self) -> dict[str, int]:
        return {r.name: r.val for r in self.registers}

    def _disassemble_at(self, address: int) -> CsInsn | None:
        try:
            code = bytes(self.emu.mem_read(address, 4))
        except UcError:
            return None
        return next(self.cs.disasm(code, address, count=1), None)

    def _describe(self, address: int) -> str:
        insn = self._disassemble_at(address)
        where = f"0x{address:08x}"
        return f"{where} ({instruction_text(insn)})" if insn else where

    def _on_instruction(self, _uc: Uc, address: int, size: int, _data: object) -> None:
        if len(self._trace) <= TRACE_LIMIT:
            self._trace.append((address, size, self._register_values()))

    def _trace_steps(self) -> list[TraceStep]:
        """Turn the recorded states into steps: each instruction and what it changed."""
        states = [values for _, _, values in self._trace] + [self._register_values()]
        steps = []
        for (address, _, before), after in zip(self._trace, states[1:], strict=False):
            insn = self._disassemble_at(address)
            text = instruction_text(insn) if insn else "?"
            changes = [
                (name, before[name], after[name])
                for name in before
                if name != "pc" and before[name] != after[name]
            ]
            steps.append(TraceStep(address, text, changes))
        return steps[:TRACE_LIMIT]

    def _on_interrupt(self, uc: Uc, number: int, _data: object) -> None:
        """Run a system call (svc), or stop on any other exception."""
        if number != INTERRUPT_SVC:
            self._stop(uc, f"CPU exception {number} at {self._describe(self._pc())}")
            return
        call = uc.reg_read(UC_ARM_REG_R7)
        match call:
            case Syscall.WRITE:
                fd, buffer, length = (
                    uc.reg_read(r) for r in (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2)
                )
                if fd not in (STDOUT, STDERR):
                    self._stop(uc, f"write to file descriptor {fd}: only 1 and 2 exist")
                    return
                try:
                    data = bytes(uc.mem_read(buffer, length))
                except UcError:
                    self._stop(uc, f"write from unmapped memory at 0x{buffer:08x}")
                    return
                self.output.append(data.decode(errors="replace"))
                uc.reg_write(UC_ARM_REG_R0, length)
            case Syscall.EXIT | Syscall.EXIT_GROUP:
                self._stop(uc, "exit")
            case _:
                self._stop(
                    uc,
                    f"unsupported system call {call} (r7): 1 (exit) and 4 (write) are implemented",
                )

    def _pc(self) -> int:
        return self.emu.reg_read(UC_ARM_REG_PC)

    def _stop(self, uc: Uc, reason: str) -> None:
        self._stop_reason = reason
        uc.emu_stop()

    # Memory

    def add_memory_item(self, item: MemoryItem) -> None:
        self.mem.add_item(item)

    def add_subroutine(self, label: str, subroutine: str, first_line: int = 1) -> None:
        """Assemble a subroutine into the subroutine memory region."""
        # Assembled where it goes, so its calls to other labels land
        encoded, _ = self.assemble(subroutine, self.mem.subroutine_region.start, first_line)
        page = self.mem.subroutine_region.find_free_page(MemoryType.SUBROUTINE, len(encoded))
        encoded, _ = self.assemble(subroutine, page.next_address, first_line)
        self.add_memory_item(
            MemoryItem(label, ItemType.RAW, MemoryType.SUBROUTINE, content=encoded)
        )


def instruction_text(insn: CsInsn) -> str:
    return f"{insn.mnemonic} {insn.op_str}".strip()
