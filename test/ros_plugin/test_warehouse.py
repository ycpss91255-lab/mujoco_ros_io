from contextlib import ExitStack
from pathlib import Path

import mj_devkit
import pytest


@pytest.mark.parametrize("prepared", [True, False])
def test_warehouse_prepare(monkeypatch, prepared):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "integration"))
    from warehouse import Warehouse

    scene = Path(mj_devkit.__file__).resolve().parents[2] / "example/warehouse_pushback.yaml"
    monkeypatch.setattr(mj_devkit.MjDriver, "_prepare", lambda self, cleanup: prepared)
    with ExitStack() as cleanup:
        assert Warehouse(scene)._prepare(cleanup) is prepared
