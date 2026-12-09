from html import escape
from typing import ClassVar

from ipykernel.kernelbase import Kernel

from arm_kernel import __version__
from arm_kernel.emulator import Emulator
from arm_kernel.preprocessor import BlockType, Preprocessor
from arm_kernel.view import View


class ArmKernel(Kernel):
    implementation = "arm_kernel"
    implementation_version = __version__
    language = "ARM Assembly"
    language_version = "ARMv7"
    language_info: ClassVar[dict] = {
        "name": "armasm",
        "mimetype": "text/x-armasm",
        "file_extension": ".s",
    }
    banner = "ARM Assembly - code an ARM CPU"

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.emulator = Emulator()
        self.view = View()

    def do_execute(
        self, code, silent, store_history=True, user_expressions=None, allow_stdin=False
    ):
        try:
            for html in self._run(code):
                if not silent:
                    self.send_response(
                        self.iopub_socket,
                        "display_data",
                        {"metadata": {}, "data": {"text/html": html}},
                    )
        except Exception as err:
            error = {
                "ename": type(err).__name__,
                "evalue": str(err),
                "traceback": [f"{type(err).__name__}: {err}"],
            }
            if not silent:
                self.send_response(self.iopub_socket, "error", error)
            return {"status": "error", "execution_count": self.execution_count, **error}

        return {
            "status": "ok",
            "execution_count": self.execution_count,
            "payload": [],
            "user_expressions": {},
        }

    def _run(self, code: str) -> list[str]:
        """Run a cell; return the HTML to display."""
        block_type, content = Preprocessor.parse(code)
        match block_type:
            case BlockType.CONFIG:
                for item in content.get("memory", {}).get("items", []):
                    self.emulator.add_memory_item(item)
                return ["<p>-- kernel configured successfully --</p>"]
            case BlockType.SUBROUTINE:
                label = content["label"]
                self.emulator.add_subroutine(label, content["code"])
                return [f"<p>-- subroutine {escape(label)} registered successfully --</p>"]
            case BlockType.TEXT:
                state = self.emulator.execute_code(content["code"])
                return [self.view.get_view(view, state) for view in content["views"]]
