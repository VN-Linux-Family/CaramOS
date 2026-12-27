"""What the look, the trial run and the checks after the upgrade have found, before texts.py makes sentences of it."""

from __future__ import annotations

from dataclasses import dataclass, field

from caramos_convert.checks import Problem
from caramos_convert.view import Simulation

# With one of these the person may go on. Every other code stops. `veyon-lab` and `veyon-pupil` are the computers of a lab with
# Veyon: 2.0 and 1.7 work together in one room, so the lab goes one computer at a time (tried with a teacher and
# a pupil on virtual machines, 2.0 and 1.7 in both directions, December 2026); a pupil's computer goes when its administrator says so.
NOTES = ("veyon-lab", "veyon-pupil", "untried", "foreign-src", "old-address", "new-address", "local-pkg", "stays", "dropped", "mysql", "mariadb", "postgresql",
         "encrypted-home", "unseen-home", "battery", "metered",
         "metered-unknown")
# What is about one account. Its name comes before the other words.
OF_AN_ACCOUNT = ("place", "account", "closed", "away")
# What an account loses is lost-app, lost-look and so on.
LOST_BY = "lost-"


@dataclass(frozen=True)
class Finding:
    """One thing that the trial run (rehearse.py) or the checks after the upgrade (finish.py) have found; the codes are
    there. As text it is a line, for the journal, for report.json, and between the processes of the trial run."""

    code: str
    words: str = ""
    account: str = ""

    def __str__(self) -> str:
        return " ".join(part for part in (self.code, self.account, self.words) if part)

    @classmethod
    def read(cls, line: str) -> Finding:
        code, _, words = line.partition(" ")
        if code not in OF_AN_ACCOUNT and not code.startswith(LOST_BY):
            return cls(code, words)
        account, _, words = words.partition(" ")
        return cls(code, words, account)


@dataclass
class Found:
    """`detail` of a problem, by code, is what its text needs:

    dpkg-broken, held, removes, missing, behind, local-pkg, stays, dropped   names of packages, one space between them
    foreign-pkg      <address> <names>, one problem for each source
    source, foreign-src, old-address, new-address, mixed   the address, without user name and password, one problem for each
    disk             <folder> <bytes needed> <bytes free>, one for each file system
    boot             <bytes needed> <bytes free>
    efi              <bytes needed> <bytes free>, `missing` when nothing is mounted there, or `read-only`
    unmeasured       empty: nobody knows how much room a copy of the system takes
    no-way           <why> <bytes needed> <bytes free>: no way back can be made (wayback.choose); stages.py finds it
    file-system      <folder> <kind>
    nvidia470        the series of the driver
    cgroup1          the word on the kernel's command line, or empty when only its effect is seen
    untried          the name of the edition (rehearse.UNTRIED). It only stops what comes after the rehearsal, for a
                     rehearsal is the way to have it tried
    veyon-lab        empty: the teacher's computer of a lab with Veyon
    veyon-pupil      empty: a pupil's computer of a lab with Veyon, which its administrator takes up
    epoptes-lab      `teacher` or `student`
    veyon-old        empty: Veyon 4.7, held by App Center's pin
    mysql, mariadb   empty: the server of a database whose data gets another form with its new version
    postgresql       <version> <cluster>, of a version that the new release has not got: it stays, and nothing moves its data
    mysql-setting, mariadb-setting   <file>:<line> <setting>, a line for each that the new server refuses
    dkms             <module>/<version>, one space between them: kernel modules that nobody brings for the new kernel. One
                     that somebody has put there by hand has no version
    dkms-kernel      packages of drivers that the new release has, and that do not build for its kernel yet (dkms.TOO_OLD)
    home             what homes.py found, as texts.home_detail of caramos-convert writes it
    encrypted-home, unseen-home   accounts, one space between them
    battery          percent
    offline          empty, or `clock`
    lists            apt's own words
    solver           apt's own words, or empty when it would upgrade nothing
    """

    problems: list[Problem] = field(default_factory=list)
    simulation: Simulation = field(default_factory=Simulation)
    # The addresses of the sources that have nothing for the new release, and are left out.
    off: list[str] = field(default_factory=list)
    # Old address -> new one, of the sources that the vendor keeps elsewhere for the new release (sources.MOVED).
    moved: dict[str, str] = field(default_factory=dict)
    timeshift: str = ""

    def add(self, code: str, detail: str = "") -> None:
        self.problems.append(Problem(code, detail, code not in NOTES))

    @property
    def stops(self) -> bool:
        return any(problem.stops for problem in self.problems)

    def has(self, *codes: str) -> bool:
        return any(problem.code in codes for problem in self.problems)
