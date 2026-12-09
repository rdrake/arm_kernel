from arm_kernel.emulator import Emulator
from arm_kernel.memory import ItemType, MemoryItem, MemoryType
from arm_kernel.preprocessor import Preprocessor

TEST_CODE_MOV = b"mov R0, #1"
TEST_CODE_ADD = b"add R0, #1"
TEST_CODE_LABEL = """
ldr r0, =test
ldr r1, [r0]
"""

TEST_SUBROUTINE_MAIN = """
mov r0, #0
bl subroutine
"""

TEST_SUBROUTINE_SUB = """
subroutine:
    mov R0, #1
    bx lr
"""


def test_emulator_label_load_ro():
    emu = Emulator()
    item = MemoryItem("test", ItemType.WORD, MemoryType.RO, 3, [1, 2, 3])
    emu.add_memory_item(item)

    emu.execute_code(TEST_CODE_LABEL)
    regs = emu.select_registers(["0-1"])
    r0 = regs[0]
    r1 = regs[1]
    want_address = emu.mem._mem_regions[MemoryType.RO].start
    assert r0.val == want_address
    assert r1.val == 1


def test_emulator_label_load_rw():
    emu = Emulator()
    item = MemoryItem("test", ItemType.WORD, MemoryType.RW, 3, [1, 2, 3])
    emu.add_memory_item(item)

    emu.execute_code(TEST_CODE_LABEL)
    regs = emu.select_registers(["0-1"])
    r0 = regs[0]
    r1 = regs[1]
    want_address = emu.mem._mem_regions[MemoryType.RW].start
    assert r0.val == want_address
    assert r1.val == 1


def test_subroutine_raw():
    emu = Emulator()
    asm_subroutine_code, _ = emu.assemble(TEST_SUBROUTINE_SUB, emu.mem.subroutine_region.start)
    subroutine_item = MemoryItem(
        "subroutine", ItemType.RAW, MemoryType.SUBROUTINE, content=asm_subroutine_code
    )

    emu.mem.add_item(subroutine_item)

    emu.execute_code(TEST_SUBROUTINE_MAIN)
    reg0 = emu.select_registers(["0"])[0]
    assert reg0.val == 1


def test_subroutine_simple():
    emu = Emulator()
    emu.add_subroutine("subroutine", TEST_SUBROUTINE_SUB)
    emu.execute_code(TEST_SUBROUTINE_MAIN)
    reg0 = emu.select_registers(["0"])[0]
    assert reg0.val == 1


def test_subroutine_calls_an_earlier_one():
    emu = Emulator()
    emu.add_subroutine("first", "first:\n    add r0, r0, #1\n    bx lr")
    emu.add_subroutine(
        "second", "second:\n    push {lr}\n    bl first\n    bl first\n    pop {lr}\n    bx lr"
    )
    emu.execute_code("mov r0, #0\nbl second")
    assert emu.select_registers(["0"])[0].val == 2


def test_keystone_reads_decimal_immediates_as_hex():
    # Why the preprocessor writes them in hex
    emu = Emulator()
    emu.execute_code("mov r0, #10")
    assert emu.select_registers(["0"])[0].val == 0x10
    _, content = Preprocessor.parse("mov r0, #10\nmov r1, #255\nadd r2, r0, #100\nmov r3, #-10")
    emu.execute_code(content["code"])
    assert [r.val for r in emu.select_registers(["0-3"])] == [10, 255, 110, 2**32 - 10]


def test_flags():
    emu = Emulator()
    emu.execute_code("mov r0, #0\ncmp r0, #1")  # 0 - 1: negative, borrow
    cpsr = emu.select_registers(["cpsr"])[0]
    assert [cpsr.flag(f) for f in "NZCV"] == [1, 0, 0, 0]


def test_register_patterns():
    emu = Emulator()
    names = lambda patterns: [r.name for r in emu.select_registers(patterns)]  # noqa: E731
    assert names(["0-2"]) == ["r0", "r1", "r2"]
    assert names(["r13", "fp"]) == ["sp", "r11"]
    assert names(["r1*", "!r1?"]) == ["r1"]
    # registers holding equal values are still distinct
    assert len(names(["0-12"])) == 13
