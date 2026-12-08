from copy import deepcopy

import pytest

from simco.config import load_rules
from simco.db import Database


@pytest.fixture
def db(tmp_path):
    database = Database(tmp_path / "test.db")
    yield database
    database.close()


@pytest.fixture
def rules():
    return deepcopy(load_rules())
