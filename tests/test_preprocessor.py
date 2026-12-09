import pytest

from arm_kernel.preprocessor import BlockType, Preprocessor


@pytest.mark.parametrize(
    ("line", "want"),
    [
        ("#10", "#0xa"),
        ("mov r0, #1", "mov r0, #1"),
        ("mov r0, #10", "mov r0, #0xa"),
        ("mov r0, #26", "mov r0, #0x1a"),
        ("ldr r0, =26", "ldr r0, =0x1a"),
        ("ldr r0, =1", "ldr r0, =1"),
        ("ldr r0, =label", "ldr r0, =label"),
        ("ldr r0, =1label", "ldr r0, =1label"),
        ("ldr r0, =10label", "ldr r0, =10label"),
        # str.replace of "#10" used to corrupt "#100" on the same line
        ("add r0, #10, #100", "add r0, #0xa, #0x64"),
        ("mov r0, #0x10", "mov r0, #0x10"),
        ("mov r0, #-10", "mov r0, #-0xa"),
        ("mov r0, #-0x10", "mov r0, #-0x10"),
    ],
)
def test_hexify_immediate_values(line, want):
    assert Preprocessor.hexify_immediate_values(line) == want


def test_process_subroutine():
    text = """__subroutine:uprcase__
    uprcase:
        mov r0, #0
    """
    res = Preprocessor.process_subroutine(text)
    assert res[0] == "uprcase"


def test_show_lines_are_views_not_code():
    _, content = Preprocessor.parse("mov r0, #1\n>>> show registers[0-2] as hex\n>>> show flags")
    assert content["code"] == "mov r0, #1\n\n"  # a line per cell line
    assert [v["view"] for v in content["views"]] == ["registers", "flags"]
    assert content["views"][0]["context"] == "0-2"
    assert content["views"][0]["format"] == "hex"


def test_config_alone_is_empty():
    assert Preprocessor.parse("__config__") == (BlockType.CONFIG, {})


def test_config_space_item():
    _, config = Preprocessor.parse(
        "__config__\nmemory:\n  items:\n    buf:\n      type: space\n      size: 8\n"
        "      access: rw"
    )
    (item,) = config["memory"]["items"]
    assert item.byte_size == 8
