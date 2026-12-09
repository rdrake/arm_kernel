from unicorn import UC_ARCH_ARM, UC_MODE_ARM, Uc

from arm_kernel.memory import (
    KB_SIZE,
    ItemType,
    Memory,
    MemoryItem,
    MemoryRegion,
    MemoryType,
    next_aligned,
)

DEFAULT_REGION_START = 0x1000
DEFAULT_REGION_END = 0x7000


def test_add_string():
    emu = Uc(UC_ARCH_ARM, UC_MODE_ARM)
    mem = Memory(emu)

    # Create item
    item = MemoryItem("test", ItemType.STRING, MemoryType.RO, content="test")
    assert item.byte_size == len("test") + 1

    address, _ = mem.add_item(item)
    assert mem.find_item("test") == (address, item.byte_size)


## MEMORY REGION


def test_memory_region_constructor():
    emu = Uc(UC_ARCH_ARM, UC_MODE_ARM)

    start = 0x4000
    end = 0x5000
    region = MemoryRegion(emu, start, end)
    assert region.start == start
    assert region.end == end


def test_memory_region_add_page():
    region = create_test_region()

    page_type = MemoryType.CODE
    page_size = 1 << 10

    # Add 2 pages
    want_start = DEFAULT_REGION_START
    for _ in range(2):
        page = region.add_page(page_size, page_type)
        assert page.capacity == page_size
        assert page.start == want_start
        assert page.type == page_type
        want_start = next_aligned(want_start + page_size)


def test_memory_region_find_free_page():
    # Setup
    region = create_test_region()
    page_type = MemoryType.RW
    page_size = 4 * KB_SIZE

    # Create an initial page
    page_1 = region.add_page(page_size, page_type)

    # Look for free page
    got_page = region.find_free_page(page_type, page_size, create=False)
    assert got_page is page_1

    # Create a new page
    got_page = region.find_free_page(page_type, page_size + 1, create=True)
    assert got_page is not page_1
    assert got_page.capacity == page_size * 2  # next multiple of KB_SIZE
    page_2 = got_page

    # Look for free page with multiple pages
    got_page = region.find_free_page(page_type, page_size, create=False)
    assert got_page is page_1
    got_page = region.find_free_page(page_type, page_size + 1, create=False)
    assert got_page is page_2

    # Modify page 1
    item = MemoryItem("test", ItemType.BYTE, page_type, 4, [1, 2, 3, 4])
    region.add_item(item)
    item_start = region._items["test"][0]
    assert item_start is page_1.start
    got_page = region.find_free_page(page_type, page_size, create=False)
    assert got_page is page_2


def test_memory_region_add_item():
    region = create_test_region()
    item = MemoryItem("test", ItemType.BYTE, MemoryType.RO, 4, [1, 2, 3, 4])
    res = region.add_item(item)
    assert res[0] == DEFAULT_REGION_START  # check item aligned with start of region


def test_memory_region_find_item():
    region = create_test_region()
    item = MemoryItem("test", ItemType.BYTE, MemoryType.RO, 4, [1, 2, 3, 4])
    added = region.add_item(item)
    assert region.find_item(item.label) == added


def create_test_region(
    start: int = DEFAULT_REGION_START, end: int = DEFAULT_REGION_END
) -> MemoryRegion:
    emu = Uc(UC_ARCH_ARM, UC_MODE_ARM)
    return MemoryRegion(emu, start, end)


def test_items_stay_word_aligned():
    mem = Memory(Uc(UC_ARCH_ARM, UC_MODE_ARM))
    mem.add_item(MemoryItem("name", ItemType.STRING, MemoryType.RW, content="abcd"))  # 5 bytes
    address, _ = mem.add_item(MemoryItem("nums", ItemType.WORD, MemoryType.RW, 2, [1, 2]))
    assert address % 4 == 0
