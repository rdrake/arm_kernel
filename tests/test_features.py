"""Line numbers in errors, endless loops, traces, system calls, changed registers."""

import re

import pytest

from arm_kernel import emulator
from arm_kernel.emulator import AssemblyError, Emulator, ExecutionError
from tests.kernel_client import html, run

MESSAGE = (
    "__config__\nmemory:\n  items:\n    msg:\n"
    "      type: string\n      content: hi\n      access: ro"
)


def test_assembly_error_names_the_cell_line(kc):
    reply, outputs = run(kc, "mov r0, #1\n>>> show registers[0]\n\nbogus r1, #10\nmov r2, #2")
    assert reply["status"] == "error"
    assert reply["ename"] == "AssemblyError"
    assert reply["evalue"].startswith("line 4: ")
    error = next(m for m in outputs if m["msg_type"] == "error")
    assert "    4 | bogus r1, #10" in error["content"]["traceback"]  # as typed, not hexified


def test_assembly_error_line_in_a_subroutine(kc):
    reply, _ = run(kc, "\n__subroutine:f__\nf:\n  mov r0, #1\n  bx lrr")
    assert reply["evalue"].startswith("line 5: ")


def test_error_line_with_labels_defined_elsewhere():
    # The branch refers to a label on a later line: only the typo fails alone
    with pytest.raises(AssemblyError) as err:
        Emulator().assemble("b end\nmov r0, #1\nmvo r1, #2\nend:", 0x1000)
    assert err.value.line == 3


def test_forward_labels_assemble():
    emu = Emulator()
    emu.execute_code("mov r0, #1\nb end\nmov r0, #2\nend:\nadd r0, r0, #1")
    assert emu.select_registers(["0"])[0].val == 2


def test_endless_loop_fails(monkeypatch):
    monkeypatch.setattr(emulator, "EMULATOR_TIMEOUT", 0.2)
    with pytest.raises(ExecutionError, match="endless loop"):
        Emulator().execute_code("mov r0, #0\nloop:\nadd r0, r0, #1\nb loop")


def test_fault_names_the_instruction():
    with pytest.raises(ExecutionError, match=re.escape("(ldr r1, [r0, #-4])")):
        Emulator().execute_code("mov r0, #0\nldr r1, [r0, #-4]")


def test_other_exceptions_fail():
    with pytest.raises(ExecutionError, match=re.escape("CPU exception 7 at 0x")) as err:
        Emulator().execute_code("bkpt #1")
    assert "(bkpt #1)" in str(err.value)


def test_trace(kc):
    reply, outputs = run(kc, "mov r0, #1\nadd r0, r0, #2\nnop\n>>> show trace")
    assert reply["status"] == "ok"
    rows = re.findall(r"<tr>(.*?)</tr>", html(outputs), re.DOTALL)[1:]
    cells = [re.findall(r"<td[^>]*>(.*?)</td>", row, re.DOTALL) for row in rows]
    assert [c[2] for c in cells] == ["mov r0, #1", "add r0, r0, #2", "nop"]
    assert cells[0][3] == "r0: 0 → 1"
    assert cells[1][3] == "r0: 1 → 3"
    assert cells[2][3] == ""


def test_trace_shows_flags(kc):
    _, outputs = run(kc, "mov r0, #1\nsubs r0, r0, #1\n>>> show trace")
    # the CPU starts with every flag set
    assert "NZCV: 1111 \u2192 0110" in html(outputs)


def test_trace_follows_calls_and_stops_at_the_limit():
    emu = Emulator()
    emu.add_subroutine("inc", "inc:\n  add r0, r0, #1\n  bx lr")
    state = emu.execute_code("mov r0, #0\nloop:\nbl inc\ncmp r0, #0x200\nbne loop", trace=True)
    steps = state.analysis["trace"]
    assert [s.instruction for s in steps[1:4]] == ["bl #0x4000", "add r0, r0, #1", "bx lr"]
    assert len(steps) == emulator.TRACE_LIMIT
    assert emu.select_registers(["0"])[0].val == 0x200  # ran to the end all the same


def test_write_and_exit(kc):
    run(kc, MESSAGE)
    code = (
        "mov r0, #1\nldr r1, =msg\nmov r2, #2\nmov r7, #4\nsvc #0\nmov r7, #1\nsvc #0\nmov r3, #9"
    )
    reply, outputs = run(kc, code + "\n>>> show registers[0,3]")
    assert reply["status"] == "ok"
    assert [m["content"]["text"] for m in outputs if m["msg_type"] == "stream"] == ["hi"]
    assert ">2<" in html(outputs)  # write returns the length in r0
    assert ">9<" not in html(outputs)  # exit stopped before mov r3


def test_output_shown_when_the_program_then_fails(kc):
    run(kc, MESSAGE)
    reply, outputs = run(
        kc, "mov r0, #1\nldr r1, =msg\nmov r2, #2\nmov r7, #4\nsvc #0\nmov r7, #3\nsvc #0"
    )
    assert reply["status"] == "error"
    assert "unsupported system call 3" in reply["evalue"]
    assert [m["content"]["text"] for m in outputs if m["msg_type"] == "stream"] == ["hi"]


def test_changed_registers_are_highlighted(kc):
    _, outputs = run(kc, "mov r1, #5\n>>> show registers[0-2]")
    rows = re.findall(r"<tr(.*?)</tr>", html(outputs), re.DOTALL)
    changed = re.findall(r'class="changed".*?<strong>(\w+):', "</tr>".join(rows), re.DOTALL)
    assert changed == ["r1"]
    _, outputs = run(kc, ">>> show registers[0-2]")
    assert 'class="changed"' not in html(outputs)
