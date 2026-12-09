from collections.abc import Callable
from html import escape
from importlib.metadata import version

from ipykernel.kernelbase import Kernel

from arm_kernel.emulator import AssemblyError, Emulator
from arm_kernel.preprocessor import BlockType, Preprocessor
from arm_kernel.view import View


class ArmKernel(Kernel):
    implementation = "arm_kernel"
    implementation_version = version("arm-jupyter-kernel")
    language = "ARM Assembly"
    language_version = "ARMv7"
    banner = "ARM Assembly - code an ARM CPU"

    def __init__(self, **kwargs: object) -> None:
        super().__init__(**kwargs)
        self.language_info = {
            "name": "armasm",
            "mimetype": "text/x-armasm",
            "file_extension": ".s",
        }
        self.emulator = Emulator()
        self.view = View()

    async def do_execute(  # noqa: PLR0913 - ipykernel's signature
        self,
        code: str,
        silent: bool,  # noqa: FBT001
        store_history: bool = True,  # noqa: ARG002, FBT001, FBT002
        user_expressions: dict | None = None,  # noqa: ARG002
        allow_stdin: bool = False,  # noqa: ARG002, FBT001, FBT002
        *,
        cell_meta: dict | None = None,  # noqa: ARG002
        cell_id: str | None = None,  # noqa: ARG002
    ) -> dict:
        def display(html: str) -> None:
            if not silent:
                self.send_response(
                    self.iopub_socket, "display_data", {"metadata": {}, "data": {"text/html": html}}
                )

        try:
            self._run(code, display, silent=silent)
        except Exception as err:  # noqa: BLE001 - any error fails the cell
            error = error_content(err, code)
            if not silent:
                self.send_response(self.iopub_socket, "error", error)
            return {"status": "error", "execution_count": self.execution_count, **error}

        return {
            "status": "ok",
            "execution_count": self.execution_count,
            "payload": [],
            "user_expressions": {},
        }

    def _run(self, code: str, display: Callable[[str], None], *, silent: bool) -> None:
        """Run a cell, displaying what it shows."""
        block_type, content = Preprocessor.parse(code)
        match block_type:
            case BlockType.CONFIG:
                for item in content.get("memory", {}).get("items", []):
                    self.emulator.add_memory_item(item)
                display("<p>-- kernel configured successfully --</p>")
            case BlockType.SUBROUTINE:
                label = content["label"]
                self.emulator.add_subroutine(label, content["code"], content["first_line"])
                display(f"<p>-- subroutine {escape(label)} registered successfully --</p>")
            case BlockType.TEXT:
                trace = any(view["view"] == "trace" for view in content["views"])
                try:
                    state = self.emulator.execute_code(content["code"], trace=trace)
                finally:
                    # What the program wrote, even if it then failed
                    if self.emulator.output and not silent:
                        self.send_response(
                            self.iopub_socket,
                            "stream",
                            {"name": "stdout", "text": "".join(self.emulator.output)},
                        )
                for view in content["views"]:
                    display(self.view.get_view(view, state))


def error_content(err: Exception, code: str) -> dict:
    """Build an error message's content: an assembly error quotes its line."""
    name = type(err).__name__
    traceback = [f"{name}: {err}"]
    if isinstance(err, AssemblyError) and err.line:
        source = code.split("\n")[err.line - 1].strip()
        traceback.append(f"    {err.line} | {source}")
    return {"ename": name, "evalue": str(err), "traceback": traceback}
