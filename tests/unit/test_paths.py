import pytest

from biblioticket.infrastructure.filesystem import checked


def test_parent_traversal(tmp_path):
    with pytest.raises(ValueError):
        checked(tmp_path / ".." / "otro")
