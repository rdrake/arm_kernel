"""The example notebooks run top to bottom without an error."""

from pathlib import Path

import nbformat
import pytest
from nbclient import NotebookClient

EXAMPLES = sorted((Path(__file__).parent.parent / "examples").glob("*.ipynb"))


@pytest.mark.parametrize("path", EXAMPLES, ids=lambda p: p.stem)
def test_example_runs(path):
    # Stacks.ipynb also checks the assembler survives its own warnings
    # (register lists out of order): keystone 0.9.2 used to crash the kernel
    nb = nbformat.read(path, as_version=4)
    NotebookClient(nb, kernel_name="arm", timeout=60).execute()
