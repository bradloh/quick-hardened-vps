import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))  # repo root
sys.path.insert(0, str(Path(__file__).parent))          # test/ (seed_preprocess, vm/)

REPO_ROOT = Path(__file__).parent.parent


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption(
        "--yaml-path",
        action="store",
        default=None,
        metavar="PATH",
        help="Path to rendered cloud-init YAML for VM integration tests",
    )
    parser.addoption(
        "--base-image",
        action="store",
        default=None,
        metavar="PATH",
        help="Base VM disk image to use (default: derived from yaml filename)",
    )
    parser.addoption(
        "--collect-logs",
        action="store_true",
        default=False,
        help="Collect VM logs into tmp/vm-logs/ on any test failure",
    )


@pytest.fixture(scope="session")
def vm(request: pytest.FixtureRequest, tmp_path_factory: pytest.TempPathFactory):
    """Boot a VM from a rendered cloud-init YAML and yield a VMHarness instance.

    The VM boots once for the entire test session; all tests sharing this
    fixture run against the same running instance.  Teardown kills QEMU and
    removes temp files after all tests complete.

    Skip condition: no --yaml-path argument passed to pytest.
    """
    yaml_path = request.config.getoption("--yaml-path")
    if not yaml_path:
        pytest.skip("no --yaml-path specified; skipping VM integration tests")

    from vm.harness import VMHarness  # noqa: PLC0415

    tmp_dir = tmp_path_factory.mktemp("vm")
    base_image = request.config.getoption("--base-image")
    harness = VMHarness(
        yaml_path=yaml_path,
        tmp_dir=tmp_dir,
        status_cb=lambda msg: print(f"\n[vm] {msg}", file=sys.stderr, flush=True),
        base_image=base_image,
    )
    harness.setup()
    yield harness

    if request.session.testsfailed and request.config.getoption("--collect-logs"):
        log_dir = REPO_ROOT / "tmp" / "vm-logs" / Path(yaml_path).stem
        harness.collect_logs(log_dir)

    harness.teardown()
