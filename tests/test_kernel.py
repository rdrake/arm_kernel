"""The kernel as Jupyter runs it: through its installed kernelspec."""

import pytest
from jupyter_client.manager import start_new_kernel


@pytest.fixture
def kc():
    km, kc = start_new_kernel(kernel_name="arm")
    yield kc
    kc.stop_channels()
    km.shutdown_kernel(now=True)


def run(kc, code, **kwargs):
    """Execute code; return the reply's content and the cell's outputs."""
    outputs = []
    reply = kc.execute_interactive(code, timeout=30, output_hook=outputs.append, **kwargs)
    outputs = [m for m in outputs if m["msg_type"] not in ("status", "execute_input")]
    return reply["content"], outputs


def html(outputs):
    return "".join(
        m["content"]["data"]["text/html"] for m in outputs if m["msg_type"] == "display_data"
    )


def test_kernel_info(kc):
    info = kc.kernel_info(reply=True)["content"]
    assert info["status"] == "ok"
    assert info["language_info"]["file_extension"] == ".s"


def test_execute_shows_registers(kc):
    reply, outputs = run(kc, "mov r0, #42\nmov r1, #7\n>>> show registers[0-1]")
    assert reply["status"] == "ok"
    assert "r0:" in html(outputs)
    assert "42" in html(outputs)
    assert "r1:" in html(outputs)


def test_every_show_line_is_displayed(kc):
    reply, outputs = run(kc, "mov r0, #1\n>>> show registers[0]\n>>> show flags")
    assert reply["status"] == "ok"
    assert "Registers" in html(outputs)
    assert "NZCV" in html(outputs)


def test_state_persists_between_cells(kc):
    run(kc, "mov r0, #5")
    _, outputs = run(kc, "add r0, r0, #1\n>>> show registers[0]")
    assert ">6<" in html(outputs)


@pytest.mark.parametrize(
    "code",
    [
        "bogus r0, #1",  # assembler
        "ldr r0, =nolabel",  # unknown symbol
        "mov r0, #0\nldr r1, [r0, #-4]",  # emulator: unmapped memory
        ">>> show nosuchview",  # view
    ],
)
def test_errors_fail_the_cell(kc, code):
    reply, outputs = run(kc, code)
    assert reply["status"] == "error", outputs
    errors = [m for m in outputs if m["msg_type"] == "error"]
    assert len(errors) == 1, outputs
    assert errors[0]["content"]["evalue"]


def test_silent_still_executes(kc):
    _, outputs = run(kc, "mov r0, #9", silent=True)
    assert outputs == []
    _, outputs = run(kc, ">>> show registers[0]")
    assert ">9<" in html(outputs)


def test_no_stray_output(kc):
    cells = [
        (
            "__config__\nmemory:\n  items:\n    nums:\n      type: word\n"
            "      content: [1, 2]\n      access: rw"
        ),
        "ldr r0, =nums\nldr r1, [r0]\n>>> show memw[nums]",
        "mov r0, #1\n>>> show stack",
    ]
    # stdout reaches the frontend on a timer, so it can land after the reply
    outputs = [m for code in cells for m in run(kc, code)[1]]
    outputs += list(run(kc, "")[1])
    assert {m["msg_type"] for m in outputs} == {"display_data"}, outputs


def test_config_and_subroutine(kc):
    reply, _ = run(kc, "__subroutine:double__\ndouble:\n  add r0, r0, r0\n  bx lr")
    assert reply["status"] == "ok"
    _, outputs = run(kc, "mov r0, #21\nbl double\n>>> show registers[0]")
    assert ">42<" in html(outputs)


def test_memory_view_shows_every_byte(kc):
    run(
        kc,
        "__config__\nmemory:\n  items:\n    s:\n      type: string\n"
        "      content: abcd\n      access: rw",
    )
    _, outputs = run(kc, ">>> show memb[s] as char")
    assert all(f">{c}<" in html(outputs) for c in "abcd"), html(outputs)
    assert r">\x00<" in html(outputs)  # the terminating NUL, the fifth byte


def test_labels_are_escaped(kc):
    reply, outputs = run(kc, "__subroutine:<b>x__\nf:\n  bx lr")
    assert reply["status"] == "ok"
    assert "&lt;b&gt;x" in html(outputs)
