default:
    @echo "just setup              install dependencies"
    @echo "just render [...]       render cloud-init YAML for all distros"
    @echo "just test [...]         run unit tests"
    @echo "just test-vm-unit [...] run VM-related unit tests"
    @echo "just vm setup           download cloud images"
    @echo "just vm check           check for updated cloud images"
    @echo "just vm [...]           manage VM sessions"

setup:
    uv sync --extra dev

render *args:
    uv run python src/render.py {{args}}

test *args:
    uv run --extra dev python -m pytest test/test_render.py test/test_seed_preprocess.py test/test_vm_harness.py test/test_vm_setup.py {{args}}

test-vm-unit *args:
    uv run --extra dev python -m pytest test/test_vm_harness.py test/test_vm_setup.py {{args}}

test-vm-harness *args:
    uv run --extra dev python -m pytest test/test_vm_harness.py test/test_vm_setup.py {{args}}

vm *args:
    uv run python test/vm/vm_cli.py {{args}}
