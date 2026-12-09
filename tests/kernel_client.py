"""Helpers to run cells on a kernel client and read what they display."""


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
