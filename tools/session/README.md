# session_check.py: does the desktop come up?

Installs the built packages on a Linux Mint and starts its session on a virtual screen, as a new user gets it. It fails
when the panel, the Start menu or the taskbar is not on the screen, or does not work. No test of a file sees that: on the
first run of our packages on Cinnamon 6.8, every patch had applied, every package was installed, and there was no panel.

```bash
sudo python3 -B tools/session/session_check.py cinnamon --debs DIR --out OUT    # or xfce
```

Run it as root in a throwaway container whose root file system is that of a Mint ISO of the same edition. It needs no
graphics card, no systemd, no login screen and no rights of the machine: `docker run --rm --security-opt
seccomp=unconfined` is enough. **Never on a computer that you want to keep**: it installs packages and adds a user.
Such an image is the `filesystem.squashfs` of the ISO, unpacked with `unsquashfs` and given to `docker import`.

- `--debs DIR` is a folder of `.deb` files to install (repeatable; the last folder that has a package counts): ours, and
  for a series that the PPA does not have yet, also the packages that ours need. Without it the root file system has CaramOS
  already.
- `--replace FILE=PATH` puts a file in the place of another one after the installation. It is how to see that the check
  still finds a fault.
- `--out DIR` gets `facts.json` (what the session said), `session.log`, `xsession.log`, `install.log` and pictures of the
  screen: the desktop, the open Start menu, and a window on the taskbar. Look at them, too.

Exit 0: all is there. Exit 1: a line `FAIL ...` for each thing that is not. A line `note, no fault in a container: ...` is an
error of Cinnamon's log that comes from the container: no logind, no polkit, no graphics card. Read it once. Exit 2: the check itself could not run: a
package that does not install, or no answer from the session.

| File | What it does |
| --- | --- |
| `session_check.py` | installs, starts the session, says the verdict |
| `inside.py` | runs in the session: waits for the desktop, asks it, takes the pictures |
| `cinnamon.py`, `xfce.py` | what to ask that desktop (`look`), and what is wrong with the answers (`problems`) |
| `bwrap-stand-in.sh`, `systemd-cat-stand-in.sh` | in the place of two programs that do nothing in a container |

**What it does not see**, so that a green run is not taken for more than it is:

- an upgrade: it installs on a fresh Mint, and without the packages that ours only recommend, which an ISO has;
- the login screen, the lock screen, the first login's windows, sound, sleep, a real graphics card, a panel full of programs;
- on Xfce the clock and the tray: the panel answers no questions, so the taskbar is judged by the panel growing;
- the sandbox of the picture loaders, which `bwrap-stand-in.sh` leaves out. The system bus is one of its own too, without
  systemd behind it.

The session is in Vietnamese, as CaramOS is installed, and it is the first one of a new user: CaramOS's look with its own
Start menu, set while Xsession runs. The bus is therefore started before Xsession, as the login screen has it.

The tests judge recorded answers, without a session: `python3 -m unittest discover -s tools/session/tests -t tools/session`.

The installation takes about a minute and the session 25 seconds. The check runs by hand before a release, and after a
change to a patch of Cinnamon or of an Xfce plugin; no workflow runs it, because GitHub has no image of a Mint ISO.
