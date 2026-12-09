import re

from jinja2 import Environment

from arm_kernel import memory
from arm_kernel.emulator import EmulatorState
from arm_kernel.registers import select_registers
from arm_kernel.templates.disassembly import SIMPLE_DISASSEMBLY_VIEW
from arm_kernel.templates.memory import MEMORY_WORD_VIEW
from arm_kernel.templates.register import DETAILED_REGISTERS_TEMPLATE, NZCV_FLAGS_VIEW
from arm_kernel.templates.stack import STACK_VIEW

re_single_label = re.compile(r"^\w+$")


class View:
    """
    View implements functionality to generate visualizations
    of the state of the CPU.
    """

    def __init__(self):
        self.env = Environment(autoescape=True)

    def get_view(self, view_config: dict, state: EmulatorState) -> str:
        """Get HTML content representing a view of the CPU state"""

        match view_config["view"]:
            case "registers":
                return self.generate_registers_view(view_config, state)
            case "stack":
                return self.generate_stack_view(view_config, state)
            case "nzcv" | "flags":
                return self.generate_nzcv_flags_view(state)
            case ("mem" | "memw" | "memh" | "memb") as mem_mode:
                return self.generate_mem_view(view_config, state, mem_mode)
            case "disassembly" | "disasm":
                return self.generate_disassembly_view(view_config, state)
            case view:
                raise ValueError(f"Unknown view {view!r}.")

    def generate_stack_view(self, view_config: dict, state: EmulatorState) -> str:
        template = self.env.from_string(STACK_VIEW)
        sp = select_registers(state.registers, ["sp"])[0]
        mem = state.memory
        sp_region = mem.stack_region
        rows = []
        for addrs in range(sp_region[1] - 3, sp.val - 4, -4):
            content = mem.read_address(addrs)
            content = int.from_bytes(content, "little")
            rows.append(
                (self._format(addrs, "hex"), self._format(content, view_config.get("format")))
            )

        context = {
            "content": rows,
            "bottom_address": self._format(sp_region[1] + 1, "hex"),
            "sp": self._format(sp.val, "hex"),
        }
        return template.render(context)

    def generate_mem_view(
        self, view_config: dict, state: EmulatorState, mem_mode: str = "memw"
    ) -> str:
        template = self.env.from_string(MEMORY_WORD_VIEW)
        mem = state.memory

        metadata, content_bytes = self._get_memory_from_context(mem, view_config["context"])
        content_bytes += bytes(-len(content_bytes) % 4)

        init_addrss = metadata[0]
        offset = 4
        match mem_mode:
            case "memh":
                cols = 2
                col_offset = 2
            case "memb":
                cols = 4
                col_offset = 1
            case "mem" | "memw":
                cols = 1
                col_offset = 4

        rows = []
        for idx in range(0, len(content_bytes) - offset + 1, offset):
            columns = []
            col_idx = idx
            for _ in range(cols):
                content = int.from_bytes(content_bytes[col_idx : col_idx + col_offset], "little")
                columns.append(self._format(content, view_config["format"], col_offset * 2))
                col_idx += col_offset
            rows.append((self._format(init_addrss + idx, "hex"), columns))

        context = {"content": rows, "cols": cols}
        return template.render(context)

    def generate_nzcv_flags_view(self, state: EmulatorState) -> str:
        template = self.env.from_string(NZCV_FLAGS_VIEW)
        cpsr = select_registers(state.registers, ["cpsr"])[0]
        context = {
            "n": cpsr.flag("N"),
            "z": cpsr.flag("Z"),
            "c": cpsr.flag("C"),
            "v": cpsr.flag("V"),
        }
        return template.render(context)

    def generate_registers_view(self, view_config: dict, state: EmulatorState) -> str:
        template = self.env.from_string(DETAILED_REGISTERS_TEMPLATE)
        if "context" in view_config and view_config["context"] is not None:
            pattern = view_config["context"].split(",")
        else:
            pattern = ["0-12"]
        selected = select_registers(state.registers, pattern)
        registers = [(r.name, self._format(r.val, view_config.get("format"))) for r in selected]
        context = {"registers": registers, "reg_count": len(selected)}
        return template.render(context)

    def generate_disassembly_view(self, view_config: dict, state: EmulatorState) -> str:
        template = self.env.from_string(SIMPLE_DISASSEMBLY_VIEW)
        rows = []
        for i in state.analysis.get("disassembly", []):
            rows.append((self._padhexa(hex(i.address)), f"0x{i.bytes.hex()}", i.mnemonic, i.op_str))

        context = {
            "disassembly": rows,
        }
        return template.render(context)

    def _format(self, val: int, format: any, size: int = 8) -> str:
        if format is None:
            return str(val)
        match format:
            case "hex":
                return self._padhexa(hex(val), size)
            case "bin":
                return bin(val)
            case "char":
                if 0 <= val <= 255:
                    return self._escape(chr(val))
                else:
                    return "NA"
            case _:
                return str(val)

    # ref: https://stackoverflow.com/questions/13927889/show-non-printable-characters-in-a-string
    @staticmethod
    def _escape(c):
        if c.isprintable():
            return c
        return f"\\x{ord(c):02x}"

    @staticmethod
    def _padhexa(s: str, size: int = 8):
        return "0x" + s[2:].zfill(size)

    def _get_memory_from_context(
        self, mem: memory.Memory, context
    ) -> tuple[tuple[int, int], bytearray]:
        if context is None or re_single_label.fullmatch(context) is None:
            raise ValueError(f"Not a label: {context!r}.")

        label = context
        addresses = mem.find_item(label)
        if addresses is None:
            raise ValueError(f"Label {label!r} not found.")

        return (addresses, mem.read_item(label))
