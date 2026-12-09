import re
from enum import Enum

import yaml

from arm_kernel.memory import ItemType, MemoryItem, MemoryType

show_re = re.compile(
    r"^>>>\s+show\s+(?P<view>[a-zA-Z]+)(\[(?P<context>[a-zA-Z0-9,\-:]*)\])?"
    r"(\s+as\s+(?P<format>[a-z]+))?"
)
decimal_imm_re = re.compile(r"(?P<prefix>[#=]-?)(?P<value>\d\d+)(?![a-zA-Z\d])")
subroutine_re = re.compile(r"__subroutine:(?P<label>\S+)__")

ITEM_TYPES = {
    "space": ItemType.SPACE,
    "word": ItemType.WORD,
    "hword": ItemType.HWORD,
    "byte": ItemType.BYTE,
    "int": ItemType.INT,
    "ascii": ItemType.STRING,
    "string": ItemType.STRING,
}
ACCESS_TYPES = {"ro": MemoryType.RO, "rw": MemoryType.RW}


class BlockType(Enum):
    TEXT = 1
    CONFIG = 2
    SUBROUTINE = 3


class Preprocessor:
    """Parse a cell: code with ">>> show" lines, __config__ (YAML) or __subroutine:<label>__."""

    @staticmethod
    def parse(text: str) -> tuple[BlockType, dict]:
        """Split a cell into its type and content.

        Code keeps one line per cell line (">>> show" lines become blank), and
        first_line is the cell line its first line is on, so errors can name
        the cell's line.
        """
        lines = text.split("\n")
        heading = next((i for i, line in enumerate(lines) if line.strip()), 0)
        block_type = Preprocessor.parse_type(lines[heading])
        body = "\n".join(lines[heading + 1 :])

        match block_type:
            case BlockType.CONFIG:
                return block_type, Preprocessor.parse_config(body)
            case BlockType.SUBROUTINE:
                label, code = Preprocessor.process_subroutine("\n".join(lines[heading:]))
                return block_type, {"label": label, "code": code, "first_line": heading + 2}
            case _:
                views, code = Preprocessor.process_code(text)
                return block_type, {"code": code, "views": views, "first_line": 1}

    @staticmethod
    def parse_type(line: str) -> BlockType:
        line = line.strip()
        if subroutine_re.match(line) is not None:
            return BlockType.SUBROUTINE
        if line == "__config__":
            return BlockType.CONFIG
        return BlockType.TEXT

    @staticmethod
    def parse_config(config: str) -> dict:
        parsed_yaml = yaml.safe_load(config.replace("\t", "  ")) or {}
        if not isinstance(parsed_yaml, dict):
            raise TypeError("__config__ must be followed by a YAML mapping.")
        parsed = {}
        if parsed_yaml.get("memory") is not None:
            parsed["memory"] = Preprocessor.parse_memory_config(parsed_yaml["memory"])
        return parsed

    @staticmethod
    def parse_memory_config(config: dict) -> dict:
        items = config.get("items")
        if items is None:
            return {}
        return {
            "items": [Preprocessor.item_from_config(label, data) for label, data in items.items()]
        }

    @staticmethod
    def item_from_config(label: str, data: dict) -> MemoryItem:
        """Create a MemoryItem from a config dict."""
        item_type = Preprocessor.get_item_type(data["type"])
        memory_type = Preprocessor.get_memory_type(data["access"])

        if item_type is ItemType.SPACE:
            return MemoryItem(label, item_type, memory_type, data["size"])
        return MemoryItem(label, item_type, memory_type, data.get("size", 1), data["content"])

    @staticmethod
    def get_item_type(val: str) -> ItemType:
        try:
            return ITEM_TYPES[val.lower()]
        except KeyError:
            raise ValueError(f"Invalid item type {val}.") from None

    @staticmethod
    def get_memory_type(val: str) -> MemoryType:
        try:
            return ACCESS_TYPES[val.lower()]
        except KeyError:
            raise ValueError(f"Invalid memory access type {val}.") from None

    @staticmethod
    def hexify_immediate_values(line: str) -> str:
        """Write decimal immediates of two digits or more in hex.

        keystone reads them as hex otherwise: #10 is 16, #-10 is -16.
        """
        return decimal_imm_re.sub(lambda m: m["prefix"] + hex(int(m["value"])), line)

    @staticmethod
    def process_code(code: str) -> tuple[list[dict], str]:
        cleaned_code = []
        views = []
        for line in code.splitlines():
            match = show_re.search(line)
            if match is not None:
                views.append(match.groupdict())
                cleaned_code.append("")
            else:
                cleaned_code.append(Preprocessor.hexify_immediate_values(line))
        return views, "\n".join(cleaned_code)

    @staticmethod
    def process_subroutine(content: str) -> tuple[str, str]:
        heading, _, code = content.partition("\n")
        match = subroutine_re.match(heading.strip())
        if match is None:
            raise ValueError(f"Not a subroutine heading: {heading!r}.")
        label = match["label"]
        _, cleaned_code = Preprocessor.process_code(code)
        return label, cleaned_code
