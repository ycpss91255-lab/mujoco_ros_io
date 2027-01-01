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


def test_warehouse_prepare_smoke(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "integration"))
    from warehouse import Warehouse

    scene = Path(mj_devkit.__file__).resolve().parents[2] / "example/warehouse_pushback.yaml"
    monkeypatch.setenv("MJ_INTEGRATION_MODE", "smoke")

    result = object()

    def prepare(self, cleanup):
        assert self.MODEL == scene
        return result

    monkeypatch.setattr(mj_devkit.MjDriver, "_prepare", prepare)
    with ExitStack() as cleanup:
        assert Warehouse(scene)._prepare(cleanup) is result


def test_warehouse_rates(monkeypatch, tmp_path):
    import asyncio
    import json
    from types import SimpleNamespace

    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "integration"))
    from warehouse import Warehouse

    async def run(self):
        pass

    config = tmp_path / "config.json"
    monkeypatch.setattr(mj_devkit.MjDriver, "main", run)
    monkeypatch.setenv("MJ_INTEGRATION_MODE", "smoke")
    monkeypatch.setattr("warehouse.Path", lambda path: config)
    sim = SimpleNamespace(config=SimpleNamespace(rate=5),
                          model=SimpleNamespace(opt=SimpleNamespace(timestep=.002)))
    driver = Warehouse(tmp_path)
    driver.sim = sim
    asyncio.run(driver.main())
    assert json.loads(config.read_text()) == {"state_hz": 500, "output_hub_hz": 5}
