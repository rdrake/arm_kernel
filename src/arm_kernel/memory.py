"""The emulator's memory: regions of pages mapped in unicorn, holding labelled items.

The map, from address 0:
- the stack (4 KiB, sp starts at its top)
- subroutines (1 MiB, read and execute)
- read-write items (2 MiB), then read-only items (2 MiB)
- the code pad where each cell runs (500 KiB)

Adapted from the Memory class of bad-address/iasm.
"""

import math
from dataclasses import dataclass, field
from enum import Enum

from sortedcontainers import SortedList
from unicorn import UC_PROT_ALL, UC_PROT_EXEC, UC_PROT_READ, Uc
from unicorn.arm_const import UC_ARM_REG_FP, UC_ARM_REG_SP

KB_SIZE = 1 << 10
MB_SIZE = 1 << 20
ALIGNMENT = 4 * KB_SIZE
WORD = 4


def next_aligned(n: int, alignment: int = ALIGNMENT) -> int:
    """Return the first multiple of alignment (a power of two) above n."""
    return (n + alignment) & -alignment


STACK_ADDR = 0x0
STACK_SZ = 4 * KB_SIZE
SUBROUTINE_MEM_START = 0x4000
SUBROUTINE_MEM_SZ = MB_SIZE
RW_MEM_START = next_aligned(SUBROUTINE_MEM_START + SUBROUTINE_MEM_SZ)
RW_MEM_SZ = 2 * MB_SIZE
RO_MEM_START = next_aligned(RW_MEM_START + RW_MEM_SZ)
RO_MEM_SZ = 2 * MB_SIZE
CODEPAD_MEM_START = next_aligned(RO_MEM_START + RO_MEM_SZ)
CODEPAD_MEM_SZ = 500 * KB_SIZE


class MemoryType(Enum):
    CODE = 1
    RO = 3
    RW = 4
    SUBROUTINE = 5
    STACK = 6


PERMISSIONS = {
    MemoryType.RW: UC_PROT_ALL,
    MemoryType.STACK: UC_PROT_ALL,
    MemoryType.RO: UC_PROT_READ,
    MemoryType.CODE: UC_PROT_EXEC | UC_PROT_READ,
    MemoryType.SUBROUTINE: UC_PROT_EXEC | UC_PROT_READ,
}


class ItemType(Enum):
    BYTE = 1
    HWORD = 2
    WORD = 4
    INT = 10
    STRING = 20
    RAW = 21
    SPACE = 0


ITEM_BYTE_SZ = {
    ItemType.BYTE: 1,
    ItemType.HWORD: 2,
    ItemType.WORD: 4,
    ItemType.INT: 4,
    ItemType.STRING: 1,
    ItemType.SPACE: 1,
    ItemType.RAW: 1,
}

Content = int | list[int] | str | bytes | None


@dataclass
class MemoryItem:
    """A labelled value in memory.

    size counts elements: the length of a space, the minimum length of a list.
    content is an int or a list of ints (byte, hword, word, int), a str (string),
    machine code (raw) or nothing (space).
    """

    label: str
    item_type: ItemType
    access: MemoryType
    size: int = 1
    content: Content = None
    byte_size: int = field(init=False)

    def __post_init__(self) -> None:
        self.byte_size = len(self.to_bytes())

    def to_bytes(self) -> bytes:
        width = ITEM_BYTE_SZ[self.item_type]
        match self.item_type, self.content:
            case ItemType.RAW, bytes() | bytearray() as code:
                return bytes(code)
            case ItemType.SPACE, _:
                return bytes(width * self.size)
            case ItemType.STRING, str() as text:
                return text.encode("ascii") + b"\x00"
            case ItemType.STRING, _:
                pass
            case _, list() as values:
                data = b"".join(v.to_bytes(width, "little") for v in values)
                return data.ljust(width * self.size, b"\x00")
            case _, int() as value:
                return value.to_bytes(width, "little")
        raise TypeError(f"Invalid content for a {self.item_type.name.lower()} item.")


class MemoryPage:
    """Mapped memory of one type, filled from its start."""

    def __init__(self, page_type: MemoryType, start: int, capacity: int) -> None:
        self.type = page_type
        self.start = start
        self.capacity = capacity
        self.size = 0
        self.next_address = start

    def add_item(self, mu: Uc, item: MemoryItem) -> None:
        mu.mem_write(self.next_address, item.to_bytes())
        self.next_address = next_aligned(self.next_address + item.byte_size, WORD)
        self.size = min(self.capacity, self.next_address - self.start)


class MemoryRegion:
    """A range of addresses for one purpose, mapped a page at a time."""

    def __init__(self, mu: Uc, start: int, end: int) -> None:
        self.start = start
        self.end = end
        self._pages = SortedList(key=lambda page: page.start)
        self._next_page_address = start
        self._mu = mu
        self._items: dict[str, tuple[int, int]] = {}

    def add_page(self, size: int = ALIGNMENT, page_type: MemoryType = MemoryType.RW) -> MemoryPage:
        if self._next_page_address + size - 1 > self.end:
            raise MemoryError(f"A page of {size} bytes does not fit in this region.")
        start = self._next_page_address
        self._mu.mem_map(start, size, PERMISSIONS[page_type])
        page = MemoryPage(page_type, start, size)
        self._pages.add(page)
        self._next_page_address = next_aligned(start + size)
        return page

    def find_free_page(
        self, page_type: MemoryType, size: int, *, create: bool = True
    ) -> MemoryPage:
        for page in self._pages:
            if page.type is page_type and page.capacity - page.size >= size:
                return page
        if not create:
            raise MemoryError(f"No free page of {size} bytes.")
        return self.add_page(ALIGNMENT * math.ceil(size / ALIGNMENT), page_type)

    def add_item(self, item: MemoryItem) -> tuple[int, int]:
        """Write the item into a page with room; return its address and size."""
        page = self.find_free_page(item.access, item.byte_size)
        address = page.next_address
        page.add_item(self._mu, item)
        self._items[item.label] = (address, item.byte_size)
        return address, item.byte_size

    def find_item(self, label: str) -> tuple[int, int] | None:
        return self._items.get(label)


class Memory:
    def __init__(self, mu: Uc) -> None:
        self._mu = mu
        self._regions = {
            MemoryType.STACK: MemoryRegion(mu, STACK_ADDR, STACK_ADDR + STACK_SZ - 1),
            MemoryType.SUBROUTINE: MemoryRegion(
                mu, SUBROUTINE_MEM_START, SUBROUTINE_MEM_START + SUBROUTINE_MEM_SZ - 1
            ),
            MemoryType.RW: MemoryRegion(mu, RW_MEM_START, RW_MEM_START + RW_MEM_SZ - 1),
            MemoryType.RO: MemoryRegion(mu, RO_MEM_START, RO_MEM_START + RO_MEM_SZ - 1),
            MemoryType.CODE: MemoryRegion(
                mu, CODEPAD_MEM_START, CODEPAD_MEM_START + CODEPAD_MEM_SZ - 1
            ),
        }
        self._regions[MemoryType.CODE].add_page(CODEPAD_MEM_SZ, MemoryType.CODE)
        self._regions[MemoryType.SUBROUTINE].add_page(SUBROUTINE_MEM_SZ, MemoryType.SUBROUTINE)
        self._regions[MemoryType.STACK].add_page(STACK_SZ, MemoryType.STACK)
        self._regions[MemoryType.RO].add_page(page_type=MemoryType.RO)
        self._regions[MemoryType.RW].add_page(page_type=MemoryType.RW)
        mu.reg_write(UC_ARM_REG_SP, STACK_ADDR + STACK_SZ)
        mu.reg_write(UC_ARM_REG_FP, STACK_ADDR + STACK_SZ)
        # Re-running a __config__ cell adds a new copy: the label points to it
        self._items: dict[str, tuple[int, int]] = {}

    @property
    def codepad_address(self) -> int:
        return self._regions[MemoryType.CODE].start

    @property
    def stack_region(self) -> tuple[int, int]:
        stack = self._regions[MemoryType.STACK]
        return stack.start, stack.end

    @property
    def subroutine_region(self) -> MemoryRegion:
        return self._regions[MemoryType.SUBROUTINE]

    def region(self, memory_type: MemoryType) -> MemoryRegion:
        return self._regions[memory_type]

    def write_code(self, code: bytes) -> None:
        self._mu.mem_write(self.codepad_address, code)

    def add_item(self, item: MemoryItem) -> tuple[int, int]:
        """Add an item to the region of its access type; return its address and size."""
        address, size = self._regions[item.access].add_item(item)
        self._items[item.label] = (address, size)
        return address, size

    def read_item(self, label: str) -> bytearray:
        address, size = self._items[label]
        return self._mu.mem_read(address, size)

    def find_item(self, label: str) -> tuple[int, int] | None:
        return self._items.get(label)

    def read_address(self, address: int, size: int = 4) -> bytearray:
        return self._mu.mem_read(address, size)
