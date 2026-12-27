"""Phòng máy (CaramOS computer lab): one-click classroom management with Veyon or Epoptes.

The teacher's computer runs Veyon Master (view the class, show the teacher's screen, lock screens, remote control,
send files, power off) or Epoptes, the lighter one, where the archive has it: Ubuntu 26.04 dropped it, and
system.epoptes_gone() asks apt. Students' computers are paired over the school LAN: the
teacher's window shows a 6-digit code, a student's window finds the teacher's computer and asks for that code, and
both computers prove that they have the same one before the key or certificate is taken. See pairing.py for the protocol, helper.py for
what runs as root, app.py for the window.
"""

STATE_DIR = "/var/lib/caramos-ota/lab"
VEYON = "veyon"
EPOPTES = "epoptes"
BACKENDS = (VEYON, EPOPTES)
TEACHER = "teacher"
STUDENT = "student"
