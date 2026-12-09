"""Assembles code with keystone and runs it on a unicorn ARM CPU."""

import ctypes
import threading
from typing import NamedTuple

from capstone import CS_ARCH_ARM, CS_MODE_ARM, Cs
from keystone import KS_ARCH_ARM, KS_MODE_ARM, Ks
from unicorn import UC_ARCH_ARM, UC_MODE_ARM, Uc, UcError
from unicorn.arm_const import UC_ARM_REG_APSR

from arm_kernel import registers
from arm_kernel.memory import ItemType, Memory, MemoryItem, MemoryType


class EmulatorState(NamedTuple):
    registers: list[registers.Register]
    memory: Memory
    analysis: dict


ASSEMBLER_TIMEOUT = 5  # seconds; keystone can hang on some bad input
EMULATOR_TIMEOUT = 5_000_000  # microseconds; stops an endless loop


class Emulator:
    def __init__(self) -> None:
        self.emu = Uc(UC_ARCH_ARM, UC_MODE_ARM)
        self.cs = Cs(CS_ARCH_ARM, CS_MODE_ARM)
        self.mem = Memory(self.emu)

        self.registers = registers.get_registers(self.emu)
        for register in self.select_registers(["0-12"]):
            register.val = 0
        self.emu.reg_write(UC_ARM_REG_APSR, 0xFFFFFFFF)

    def select_registers(self, patterns: list[str]) -> list[registers.Register]:
        return registers.select_registers(self.registers, patterns)

    def assemble(self, code: str, address: int = 0) -> tuple[bytes, int]:
        """Assemble code for the given address: (machine code, instruction count).

        A new keystone for each call: one that has warned (on a register list
        out of order, say) can crash the process on its next call. It runs in a
        thread so that a hang on bad input becomes an error.
        """
        assembler = Ks(KS_ARCH_ARM, KS_MODE_ARM)
        assembler.sym_resolver = self._resolve_symbol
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
            raise TimeoutError("The assembler hung: check the syntax.")
        if isinstance(result[0], Exception):
            raise result[0]
        return result[0]

    def _resolve_symbol(self, symbol: bytes, value: ctypes._Pointer) -> bool:
        """Keystone's callback: a label is the address of a memory item."""
        item = self.mem.find_item(symbol.decode())
        if item is None:
            return False
        value[0] = item[0]
        return True

    def execute_code(self, code: str) -> EmulatorState:
        start = self.mem.codepad_address
        assembled, count = self.assemble(code, start)

        # Valid assembly without instructions (like a comment)
        if not assembled:
            return EmulatorState(self.registers, self.mem, {})

        disassembly = list(self.cs.disasm(assembled, offset=start, count=count))

        self.mem.write_code(assembled)
        end = start + len(assembled)
        self.emu.ctl_remove_cache(start, end + 1)
        try:
            self.emu.emu_start(start, end, timeout=EMULATOR_TIMEOUT)
        except UcError as err:
            raise RuntimeError(f"Error executing: {err}") from err

        return EmulatorState(self.registers, self.mem, {"disassembly": disassembly})

    def add_memory_item(self, item: MemoryItem) -> None:
        self.mem.add_item(item)

    def add_subroutine(self, label: str, subroutine: str) -> None:
        """Assemble a subroutine into the subroutine memory region."""
        # Assembled where it goes, so its calls to other labels land
        encoded, _ = self.assemble(subroutine, self.mem.subroutine_region.start)
        page = self.mem.subroutine_region.find_free_page(MemoryType.SUBROUTINE, len(encoded))
        encoded, _ = self.assemble(subroutine, page.next_address)
        self.add_memory_item(
            MemoryItem(label, ItemType.RAW, MemoryType.SUBROUTINE, content=encoded)
        )
