"""The settings of MySQL 8.0 that MySQL 8.4 does not know any more, and those of MariaDB 10.11 that MariaDB 11.8 refuses. A server
with one of them does not start. The script of MySQL's package fails over that, and the upgrade would stop halfway; that of
MariaDB's says nothing, and the person would find a dead server afterwards (tried with the packages of Ubuntu)."""

from __future__ import annotations

import re
from collections.abc import Collection, Iterator
from pathlib import Path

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
# Where the server begins to read. Ubuntu's file has the folders conf.d and mysql.conf.d in it.
PLACES = ("/etc/my.cnf", "/etc/mysql/my.cnf")
# The same for MariaDB: what mariadbd 10.11.14 of 24.04 lists, each in a file of its own, and mariadbd 11.8.6 of 26.04 answers with
# "unknown variable". What it lists and refuses itself (large-files-support, version-comment) cannot be in a file that works
# today. All that it takes for the sake of older files, such as innodb-file-format, 11.8 takes as well.
GONE_MARIADB = frozenset("debug-no-thread-alarm innodb-change-buffer-max-size max-tmp-tables old-alter-table".split())
# These are there still, and stop 11.8 with a value that 10.11 took.
VALUES_MARIADB = {
    "innodb-doublewrite": re.compile(r"(?!(?:on|off|fast|[012])$).+", re.IGNORECASE),    # `true`, `yes`
    "optimizer-adjust-secondary-key-costs": re.compile(r".*[a-z_]{3}.*", re.IGNORECASE),    # names, and a number today
    "optimizer-switch": re.compile(r".*engine_condition_pushdown.*", re.IGNORECASE),
}
SERVER_MARIADB = ("mysqld", "server", "mysqld-11.8", "mariadb", "mariadb-11.8", "mariadbd", "mariadbd-11.8", "client-server", "galera")
# The parts that MariaDB's servers read, the old one and the new one, and where the data is when none of them says so.
OF_MARIADB = re.compile(r"(?:mysqld|server|mariadbd?)(?:-\d+\.\d+)?")
FOLDER = "/var/lib/mysql"


def _name(setting: str, gone: Collection[str]) -> str:
    """As the server reads it: with - or _, and with `skip` before one that is a yes or no. One with `loose` before it stops nothing."""
    name = setting.replace("_", "-").lower()
    return name if name in gone else re.sub("^(skip|disable|enable|maximum)-", "", name)


def refused(root: Path) -> list[str]:
    """`<file>:<line> <setting>`, as the person has written it. The server itself names only the first, and stops."""
    return [f"/{path.relative_to(root)}:{number} {name}" for path, number, part, name, _value in _settings(root)
            if part in SERVER and _name(name, GONE) in GONE]


def refused_by_mariadb(root: Path) -> list[str]:
    """The same for a computer with MariaDB."""
    found = []
    for path, number, part, setting, value in _settings(root):
        name = _name(setting, GONE_MARIADB)
        stops = VALUES_MARIADB.get(name)
        if part in SERVER_MARIADB and (name in GONE_MARIADB or stops and stops.fullmatch(_value(value))):
            found.append(f"/{path.relative_to(root)}:{number} {setting}")
    return found


def _value(written: str) -> str:
    return written.partition("#")[0].strip().strip("\"'")


def moved(root: Path) -> str:
    """The folder that the person has given to MariaDB for the data, or "". The package of 11.8 does not ask the settings: it writes
    a file 99-legacy-datadir.cnf, which is read after all others and says /var/lib/mysql, when an old copy of the data is there
    still, and its AppArmor profile knows only its own folders. The server would run with other data, or not at all."""
    said = FOLDER
    for _path, _number, part, name, value in _settings(root):
        if OF_MARIADB.fullmatch(part) and name.replace("_", "-").lower() == "datadir":
            said = _value(value).rstrip("/") or said
    return "" if said == FOLDER else said


def _settings(root: Path) -> Iterator[tuple[Path, int, str, str, str]]:
    seen: set[Path] = set()    # my.cnf is a link to another of them, and a file can name itself
    for place in PLACES:
        yield from _read(root, root / place.lstrip("/"), seen)


def _read(root: Path, path: Path, seen: set[Path]) -> Iterator[tuple[Path, int, str, str, str]]:
    """One file and those that it names, in the order of the server: the file, the line, the part, the setting and its value."""
    if path.resolve() in seen:
        return
    seen.add(path.resolve())
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return
    part = ""
    for number, line in enumerate(lines, 1):
        if match := re.match(r"\s*!include(dir)?\s+(.*\S)", line):
            other = root / match[2].lstrip("/")
            for file in sorted(other.glob("*.cnf")) if match[1] else [other]:
                yield from _read(root, file, seen)
        elif match := re.match(r"\s*\[([^\]]+)\]", line):
            part = match[1].strip()
        elif match := re.match(r"\s*([\w-]+)\s*(?:=(.*))?", line):
            yield path, number, part, match[1], match[2] or ""
