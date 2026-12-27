"""The settings of MySQL 8.0 that MySQL 8.4 does not know any more. A server with one of them does not start, the script of its
package fails over that, and the upgrade would stop halfway (tried with the packages of Ubuntu)."""

from __future__ import annotations

import re
from pathlib import Path

from caramos_convert.checks import _word

# What mysqld 8.0.46 of 24.04 lists and mysqld 8.4.13 of 26.04 answers with "unknown variable", each tried in a file of its own.
GONE = frozenset("""
abort-slave-event-count admin-ssl avoid-temporal-upgrade binlog-transaction-dependency-tracking
character-set-client-handshake default-authentication-plugin disconnect-slave-event-count expire-logs-days innodb
language log-bin-use-v1-row-events master-info-file master-info-repository new no-dd-upgrade old old-style-user-limits
relay-log-info-file relay-log-info-repository show-old-temporals skip-host-cache slave-rows-search-algorithms ssl
transaction-write-set-extraction
""".split())
# The parts of the files that the new server reads.
SERVER = ("mysqld", "server", "mysqld-8.4")
PLACES = ("etc/my.cnf", "etc/mysql/my.cnf", "etc/mysql/conf.d/*.cnf", "etc/mysql/mysql.conf.d/*.cnf")


def _name(setting: str) -> str:
    """As the server reads it: with - or _, and with `skip` before one that is a yes or no."""
    name = setting.replace("_", "-").lower()
    return name if name in GONE else re.sub("^(skip|disable|enable)-", "", name)


def refused(root: Path) -> list[str]:
    """`<file>:<line> <setting>`, as the person has written it. The server itself names only the first, and stops."""
    found = {}
    for path in (path for place in PLACES for path in sorted(root.glob(place))):
        part = ""
        for number, line in enumerate(_word(path).splitlines(), 1):
            if match := re.match(r"\s*\[([^\]]+)\]", line):
                part = match[1].strip()
            elif part in SERVER and (match := re.match(r"\s*([\w-]+)", line)) and _name(match[1]) in GONE:
                # my.cnf is a link to another of them.
                found[path.resolve(), number] = f"/{path.relative_to(root)}:{number} {match[1]}"
    return list(found.values())
