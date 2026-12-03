import errno
import json
import os
from pathlib import Path
import socket
import sqlite3
import sys

def witness_step(name):
    with open("/work/proof-steps", "a", encoding="ascii") as log:
        log.write(f"done {name}\n")


operation = sys.argv[1]
assert operation in ("write", "reopen")
assert sys.version_info[:3] == (3, 12, 16)
# Never attempt the synthetic address if another interface exists.
assert {name for _, name in socket.if_nameindex()} == {"lo"}
with socket.socket() as probe:
    assert probe.connect_ex(("192.0.2.1", 443)) == errno.ENETUNREACH
witness_step("child-network-denied")
with sqlite3.connect("/work/witness.sqlite") as connection:
    version, source = connection.execute("select sqlite_version(), sqlite_source_id()").fetchone()
    if operation == "write":
        connection.execute("create table witness (value text not null)")
        connection.execute("insert into witness values ('committed')")
    witness = connection.execute("select value from witness").fetchone()[0]
witness_step("child-sqlite-readback")
budget = os.statvfs("/work")
assert budget.f_blocks * budget.f_frsize == 256 * 1024**2
denied = False
if operation == "reopen":
    block = b"\0" * (1024 * 1024)
    try:
        for name in ("first", "second"):
            with Path("/work", name).open("xb", buffering=0) as output:
                for _ in range(160):
                    output.write(block)
    except OSError as error:
        assert error.errno == errno.ENOSPC
        assert Path("/work/first").stat().st_size == 160 * len(block)
        denied = True
    assert denied
    witness_step("child-shared-storage-denied")
print(json.dumps({"sqlite": version, "source": source, "witness": witness,
                  "no_route": True, "enospc": denied}))
