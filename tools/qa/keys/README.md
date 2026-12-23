# Keys used by tools/qa

## linuxmint-archive.gpg: Linux Mint Repository Signing Key

`cinnamon_patch_check.py` checks the `Release` file of `packages.linuxmint.com` with this key (`gpgv --keyring`),
then every `Packages.gz` it reads against the SHA256 in that `Release`.

Fingerprint of the committed key: `302F0738F465C1535761F965A6616109451BBBF2`

- User ID: `Linux Mint Repository Signing Key <root@linuxmint.com>`, RSA 4096, created 2016-05-24, no expiry.
- The file holds this one public key (with its encryption subkey `6F8CE98A8586A931CB684A028A44C22EA5D54F76`) in
  binary form, as `gpg --export` writes it and `gpgv --keyring` reads it. It holds no secret key.
- `tests/test_cinnamon_patch_check.py` (`test_committed_key_fingerprint`) fails when the file and the fingerprint
  above differ.

Mint publishes the fingerprint of its ISO signing key, not of its repository key, so the repository key was taken
from Mint's own ISO, whose checksum that ISO key signs. The chain, checked on 21/12/2026, every gpg and gpgv call in a
new empty `GNUPGHOME`:

1. **Mint's ISO is the one Mint signed.**
   - The fingerprint of the Linux Mint ISO signing key is published in Mint's installation guide,
     <https://linuxmint-installation-guide.readthedocs.io/en/latest/verify.html>. linuxmint.com links it as
     <https://linuxmint.com/verify.php> (an HTTP 302 to that page) and from the "Integrity and authenticity checks"
     of every download page, such as <https://linuxmint.com/edition.php?id=326> (22.3 Cinnamon):
     `27DE B156 44C6 B3CF 3BD7 D291 300F 846B A25B AE09`.
   - The key with that fingerprint from keyserver.ubuntu.com
     (<https://keyserver.ubuntu.com/pks/lookup?op=get&options=mr&search=0x27DEB15644C6B3CF3BD7D291300F846BA25BAE09>)
     and from keys.openpgp.org, the keyserver the guide names, is the same:
     `Linux Mint ISO Signing Key <root@linuxmint.com>`, fingerprint `27DEB15644C6B3CF3BD7D291300F846BA25BAE09`.
   - `sha256sum.txt` and `sha256sum.txt.gpg` of 22.3, from the links on the download page
     (<https://mirrors.kernel.org/linuxmint/stable/22.3/sha256sum.txt>, `.gpg`):
     `gpgv --status-fd 1 --keyring <ISO key> sha256sum.txt.gpg sha256sum.txt` gives
     `VALIDSIG 27DEB15644C6B3CF3BD7D291300F846BA25BAE09 2026-01-11` (Good signature).
   - `sha256sum linuxmint-22.3-cinnamon-64bit.iso` (Mint's ISO kept in the main checkout, 3 091 660 800 bytes) gives
     `a081ab202cfda17f6924128dbd2de8b63518ac0531bcfe3f1a1b88097c459bd4`, the line for that ISO in `sha256sum.txt`.
2. **The repository key in that ISO.**
   - `xorriso -osirrox on -indev linuxmint-22.3-cinnamon-64bit.iso -extract /casper/filesystem.squashfs <dir>` (no
     mount, no root), then `unsquashfs` of `var/lib/dpkg/info/linuxmint-keyring.list`: the package ships
     `/usr/share/keyrings/linuxmint-keyring.gpg` and `/etc/apt/trusted.gpg.d/linuxmint-keyring.gpg`.
   - Both hold one key, `302F0738F465C1535761F965A6616109451BBBF2`, `Linux Mint Repository Signing Key
     <root@linuxmint.com>`. `usr/share/keyrings/linuxmint-keyring.gpg` matches its line in
     `linuxmint-keyring.md5sums` (`0d77602ebdd07ae17b8555f492652426`).
   - `gpg --import usr/share/keyrings/linuxmint-keyring.gpg`, then `gpg --export
     302F0738F465C1535761F965A6616109451BBBF2 > linuxmint-archive.gpg`. The result (sha256
     `603dcf3ba2b9b0d7cbdb244b1ddae966b3504b23d3ddc7e3034b66e8b3ec9845`) is the same, byte for byte, as the ISO's
     `/etc/apt/trusted.gpg.d/linuxmint-keyring.gpg`, the file apt on Mint 22.3 checks the repository with.
3. **That key signs the repository today.**
   - `packages.linuxmint.com` has no `dists/zena/InRelease` (HTTP 404; nor for wilma, xia or zara): it publishes
     `Release` with a detached `Release.gpg`, which apt falls back to.
   - `gpgv --status-fd 1 --keyring linuxmint-archive.gpg Release.gpg Release` on
     <http://packages.linuxmint.com/dists/zena/Release> (`Date: Fri, 18 Dec 2026 12:13:00 UTC`) gives
     `VALIDSIG 302F0738F465C1535761F965A6616109451BBBF2 2026-12-18` (Good signature).
   - keyserver.ubuntu.com
     (<https://keyserver.ubuntu.com/pks/lookup?op=index&options=mr&fingerprint=on&search=0xA6616109451BBBF2>) gives
     the same fingerprint and user ID for that key.

When Mint changes its repository key, the daily run fails (exit 2) with
`Release: bad signature (signer <key id>: ERRSIG, NO_PUBKEY)`. Take the new key by the same chain from the newest
Mint ISO, then replace the file and the fingerprint above in one pull request.

## linuxmint-iso.gpg: Linux Mint ISO Signing Key

`convert/make-vm.sh` pins the sha256 of every Mint ISO it downloads. `tests/test_convert_tools.py`
(`test_every_iso_is_pinned`) checks each pin against Mint's `sha256sum.txt` in `convert/sums/<release>/`, and the
signature of that file (`sha256sum.txt.gpg`) with this key.

- The key whose fingerprint Mint's installation guide publishes (step 1 above):
  `27DEB15644C6B3CF3BD7D291300F846BA25BAE09`, `Linux Mint ISO Signing Key <root@linuxmint.com>`, RSA 4096, created
  2016-06-07. The file holds this public key alone, exported with `export-minimal` (no third-party signatures).
- Taken on 23/12/2026 from keyserver.ubuntu.com by that fingerprint, in a new empty `GNUPGHOME`. The guide's page
  answered HTTP 429 that day; the fingerprint is the one read there on 21/12 (step 1 above).
- `sha256sum.txt` and `.gpg` of 22, 22.1, 22.2, 22.3, 21.3 and 27 from
  `https://mirrors.edge.kernel.org/linuxmint/stable/<release>/`, of LMDE from `…/linuxmint/debian/`
  (`mirrors.kernel.org` answered every file with an empty HTTP 301 that day). `gpgv` with this key gives `VALIDSIG
  27DEB15644C6B3CF3BD7D291300F846BA25BAE09` for each, signed 2024-07-22 (22), 2025-01-14 (22.1), 2025-09-02 (22.2),
  2026-01-11 (22.3), 2024-01-18 (21.3), 2026-12-16 (27) and 2025-10-09 (LMDE).
