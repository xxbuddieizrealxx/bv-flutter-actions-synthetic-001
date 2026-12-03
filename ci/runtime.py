import errno
import os
from pathlib import Path
import socket
import sqlite3
import subprocess
import sys

expected = ("3.53.1", "2026-05-05 10:34:17 c88b22011a54b4f6fbd149e9f8e4de77658ce58143a1af0e3785e4e6475127e9")
assert sys.version_info[:3] == (3, 12, 16)
if len(sys.argv) == 2:
    with sqlite3.connect("/work/witness.sqlite") as connection:
        actual = connection.execute("select sqlite_version(), sqlite_source_id()").fetchone()
        assert actual == expected
        with socket.socket() as probe:
            assert probe.connect_ex(("192.0.2.1", 443)) == errno.ENETUNREACH
        if sys.argv[1] == "write":
            connection.execute("create table witness (value text not null)")
            connection.execute("insert into witness values ('committed')")
        else:
            assert connection.execute("select value from witness").fetchall() == [("committed",)]
else:
    for operation in ("write", "read"):
        subprocess.run([sys.executable, "-I", "-B", __file__, operation], check=True)
    assert os.statvfs("/work").f_blocks * os.statvfs("/work").f_frsize == 256 * 1024**2
    block = b"\0" * (1024 * 1024)
    try:
        for name in ("first", "second"):
            with Path("/work", name).open("xb", buffering=0) as output:
                for _ in range(160):
                    output.write(block)
    except OSError as error:
        assert error.errno == errno.ENOSPC and Path("/work/first").stat().st_size == 160 * len(block)
    else:
        raise AssertionError("aggregate write limit was not enforced")
    print("Python 3.12.16, SQLite 3.53.1: commit/restart, child no-route and aggregate ENOSPC PASS")

