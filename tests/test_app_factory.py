import pytest

from roundtable.app import create_app


@pytest.mark.asyncio
async def test_app_factory_returns_quart_instance():
    app = create_app()
    assert app.name == "roundtable"
