"""外部复核委派测试的公共夹具：每个用例前清空委派仓并复位序号，保证相互独立。"""
import pytest

from app.store import store
from app.services.external_review import MODULE, META_ID, SEQ_FIELD


@pytest.fixture(autouse=True)
def reset_external_review():
    with store.edit(MODULE):
        store.rows(MODULE).clear()
        store.rows(MODULE).append({"id": META_ID, SEQ_FIELD: 0})
    yield
