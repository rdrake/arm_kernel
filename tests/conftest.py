import pytest
from jupyter_client.manager import start_new_kernel


@pytest.fixture
def kc():
    km, kc = start_new_kernel(kernel_name="arm")
    yield kc
    kc.stop_channels()
    km.shutdown_kernel(now=True)
