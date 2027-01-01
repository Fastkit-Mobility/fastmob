import time
from datetime import datetime, timedelta, timezone

import pytest
from fastmob.utils._time import unix_seconds


@pytest.mark.skipif(not hasattr(time, "tzset"), reason="requires POSIX timezone support")
def test_model_dates_do_not_depend_on_host_timezone(monkeypatch):
    try:
        with monkeypatch.context() as patch:
            patch.setenv("TZ", "EST5")
            time.tzset()
            assert unix_seconds(datetime(1970, 1, 1)) == 0  # noqa: DTZ001 - deliberate naive input
            assert unix_seconds(datetime(1970, 1, 1, 2, tzinfo=timezone(timedelta(hours=2)))) == 0
    finally:
        time.tzset()
