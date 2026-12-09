from collections import namedtuple

from arm_kernel.preprocessor import BlockType, Preprocessor


def test_hexify_immediate_values():
    TestCase = namedtuple("TestCase", ("input", "want"))
    tests = [
        TestCase("#10", f"#{hex(10)}"),
        TestCase("mov r0, #1", "mov r0, #1"),
        TestCase("mov r0, #10", "mov r0, #0xa"),
        TestCase("mov r0, #26", f"mov r0, #{hex(26)}"),
        TestCase("ldr r0, =26", f"ldr r0, ={hex(26)}"),
        TestCase("ldr r0, =1", "ldr r0, =1"),
        TestCase("ldr r0, =label", "ldr r0, =label"),
        TestCase("ldr r0, =1label", "ldr r0, =1label"),
        TestCase("ldr r0, =10label", "ldr r0, =10label"),
    ]
    for test in tests:
        got = Preprocessor.hexify_immediate_values(test.input)
        assert got == test.want


def test_process_subroutine():
    TEXT = """__subroutine:uprcase__
    uprcase:
        mov r0, #0
    """
    res = Preprocessor.process_subroutine(TEXT)
    assert res[0] == "uprcase"


def test_hexify_each_value_on_its_own():
    # str.replace of "#10" used to corrupt "#100" on the same line
    assert Preprocessor.hexify_immediate_values("add r0, #10, #100") == "add r0, #0xa, #0x64"
    assert Preprocessor.hexify_immediate_values("mov r0, #0x10") == "mov r0, #0x10"
    assert Preprocessor.hexify_immediate_values("mov r0, #-10") == "mov r0, #-0xa"
    assert Preprocessor.hexify_immediate_values("mov r0, #-0x10") == "mov r0, #-0x10"


def test_show_lines_are_views_not_code():
    _, content = Preprocessor.parse("mov r0, #1\n>>> show registers[0-2] as hex\n>>> show flags")
    assert content["code"] == "mov r0, #1"
    assert [v["view"] for v in content["views"]] == ["registers", "flags"]
    assert content["views"][0]["context"] == "0-2" and content["views"][0]["format"] == "hex"


def test_config_alone_is_empty():
    assert Preprocessor.parse("__config__") == (BlockType.CONFIG, {})


def test_config_space_item():
    _, config = Preprocessor.parse(
        "__config__\nmemory:\n  items:\n    buf:\n      type: space\n      size: 8\n"
        "      access: rw"
    )
    (item,) = config["memory"]["items"]
    assert item.byte_size == 8
