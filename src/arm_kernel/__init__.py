"""A Jupyter kernel for ARM assembly."""

from importlib.metadata import version

from .arm_kernel import ArmKernel

__version__ = version("arm-jupyter-kernel")
__all__ = ["ArmKernel"]
