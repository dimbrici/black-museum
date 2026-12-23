import pytest

import datakit


def test_public_names():
    assert callable(datakit.export_records)
    assert callable(datakit.import_records)


def test_import_is_not_written_yet():
    with pytest.raises(NotImplementedError):
        datakit.import_records("", "csv")
