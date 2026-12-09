"""HTML views of the CPU state, for ">>> show" lines."""

import re

from jinja2 import Environment

from arm_kernel.emulator import TRACE_LIMIT, EmulatorState
from arm_kernel.memory import WORD
from arm_kernel.registers import FLAGS, select_registers
from arm_kernel.templates.disassembly import SIMPLE_DISASSEMBLY_VIEW
from arm_kernel.templates.memory import MEMORY_WORD_VIEW
from arm_kernel.templates.register import DETAILED_REGISTERS_TEMPLATE, NZCV_FLAGS_VIEW
from arm_kernel.templates.stack import STACK_VIEW
from arm_kernel.templates.trace import TRACE_VIEW

LABEL_RE = re.compile(r"\w+")
BYTE_MAX = 0xFF
# memory view: (columns per word, bytes per column)
MEMORY_LAYOUTS = {"mem": (1, 4), "memw": (1, 4), "memh": (2, 2), "memb": (4, 1)}


class View:
    def __init__(self) -> None:
        env = Environment(autoescape=True)
        self.templates = {
            "registers": env.from_string(DETAILED_REGISTERS_TEMPLATE),
            "flags": env.from_string(NZCV_FLAGS_VIEW),
            "stack": env.from_string(STACK_VIEW),
            "memory": env.from_string(MEMORY_WORD_VIEW),
            "disassembly": env.from_string(SIMPLE_DISASSEMBLY_VIEW),
            "trace": env.from_string(TRACE_VIEW),
        }

    def get_view(self, view_config: dict, state: EmulatorState) -> str:
        """Render the view a ">>> show" line asks for."""
        fmt = view_config.get("format")
        match view_config["view"]:
            case "registers":
                return self.registers_view(state, view_config.get("context"), fmt)
            case "stack":
                return self.stack_view(state, fmt)
            case "nzcv" | "flags":
                return self.flags_view(state)
            case "mem" | "memw" | "memh" | "memb" as mode:
                return self.memory_view(state, view_config.get("context"), mode, fmt)
            case "disassembly" | "disasm":
                return self.disassembly_view(state)
            case "trace":
                return self.trace_view(state, fmt)
            case view:
                raise ValueError(f"Unknown view {view!r}.")

    def registers_view(self, state: EmulatorState, context: str | None, fmt: str | None) -> str:
        patterns = context.split(",") if context else ["0-12"]
        changed = state.analysis.get("changed", set())
        registers = [
            (r.name, format_value(r.val, fmt), r.name in changed)
            for r in select_registers(state.registers, patterns)
        ]
        return self.templates["registers"].render(
            registers=registers, any_changed=any(r[2] for r in registers)
        )

    def flags_view(self, state: EmulatorState) -> str:
        cpsr = select_registers(state.registers, ["cpsr"])[0]
        flags = {name.lower(): cpsr.flag(name) for name in "NZCV"}
        return self.templates["flags"].render(**flags)

    def stack_view(self, state: EmulatorState, fmt: str | None) -> str:
        """Show the words from the bottom of the stack (its highest address) down to sp."""
        sp = select_registers(state.registers, ["sp"])[0].val
        _, top = state.memory.stack_region
        rows = [
            (
                format_value(address, "hex"),
                format_value(int.from_bytes(state.memory.read_address(address), "little"), fmt),
            )
            for address in range(top + 1 - WORD, sp - WORD, -WORD)
        ]
        return self.templates["stack"].render(
            content=rows,
            bottom_address=format_value(top + 1, "hex"),
            sp=format_value(sp, "hex"),
        )

    def memory_view(
        self, state: EmulatorState, label: str | None, mode: str, fmt: str | None
    ) -> str:
        """Show a memory item, a word per row, split into words, half-words or bytes."""
        if label is None or not LABEL_RE.fullmatch(label):
            raise ValueError(f"Not a label: {label!r}.")
        item = state.memory.find_item(label)
        if item is None:
            raise ValueError(f"Label {label!r} not found.")
        start, _ = item
        data = bytes(state.memory.read_item(label))
        data += bytes(-len(data) % WORD)

        cols, width = MEMORY_LAYOUTS[mode]
        rows = [
            (
                format_value(start + row, "hex"),
                [
                    format_value(
                        int.from_bytes(data[at : at + width], "little"), fmt, digits=width * 2
                    )
                    for at in range(row, row + WORD, width)
                ],
            )
            for row in range(0, len(data), WORD)
        ]
        return self.templates["memory"].render(content=rows, cols=cols)

    def disassembly_view(self, state: EmulatorState) -> str:
        rows = [
            (format_value(i.address, "hex"), f"0x{i.bytes.hex()}", i.mnemonic, i.op_str)
            for i in state.analysis.get("disassembly", [])
        ]
        return self.templates["disassembly"].render(disassembly=rows)

    def trace_view(self, state: EmulatorState, fmt: str | None) -> str:
        """Show each instruction the cell ran, with the registers it changed."""
        steps = state.analysis.get("trace", [])
        rows = [
            (
                number,
                format_value(step.address, "hex"),
                step.instruction,
                ", ".join(format_change(name, old, new, fmt) for name, old, new in step.changes),
            )
            for number, step in enumerate(steps, start=1)
        ]
        return self.templates["trace"].render(
            steps=rows, truncated=len(steps) >= TRACE_LIMIT, limit=TRACE_LIMIT
        )


def format_value(value: int, fmt: str | None, digits: int = 8) -> str:
    """Write a value as hex (zero-padded), bin, char or (by default) decimal."""
    match fmt:
        case "hex":
            return f"0x{value:0{digits}x}"
        case "bin":
            return bin(value)
        case "char":
            if value > BYTE_MAX:
                return "NA"
            char = chr(value)
            return char if char.isprintable() else f"\\x{value:02x}"
        case _:
            return str(value)


def format_change(name: str, old: int, new: int, fmt: str | None) -> str:
    """Write a register's change; cpsr's as its NZCV flags."""
    if name == "cpsr":
        return f"NZCV: {flag_bits(old)} \u2192 {flag_bits(new)}"
    return f"{name}: {format_value(old, fmt)} \u2192 {format_value(new, fmt)}"


def flag_bits(cpsr: int) -> str:
    return "".join(str((cpsr >> FLAGS[flag]) & 1) for flag in "NZCV")
