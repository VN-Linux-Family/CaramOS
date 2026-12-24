# opensc: Ubuntu 24.04's OpenSC with fixes for Vietnamese USB tokens

Ubuntu 24.04 ships OpenSC 0.25.0~rc1-1ubuntu0.2. Ký số CaramOS (`packages/caramos-ky-so`) signs through its
`opensc-pkcs11.so`, and with that version:

- the Feitian ePass2003 tokens that almost every Vietnamese CA issues, set up by the CA's Windows middleware, show
  as "token not recognized": their certificates and keys live in Feitian's own layout (DF `3F00/2003`, FCI name
  `ENTERSAFE-ESPK`), not in a PKCS#15 tree;
- the epass2003 driver never reports the PIN retry counter, so no application can warn before the last try;
- a signature fails with `CKR_GENERAL_ERROR` when another program opened the token in between, because the card
  then drops this program's secure-messaging session.

This recipe rebuilds Ubuntu's own source package with five quilt patches and uploads it to
`ppa:vietnamlinuxfamily/caram-os` as `0.25.0~rc1-1ubuntu0.2+caramos1`.

## Patches

Applied in this order, from `debian/patches/series` after Ubuntu's own patches:

| Patch | What it does | Upstream status (29/11/2026) |
|---|---|---|
| `caramos-0001-epass2003-pin-info-backport-867f25a4.patch` | PIN GET_INFO answers with the retry counter | Backport of 867f25a4, merged in master 07/11/2026, not released |
| `caramos-0002-sm-retry-after-6988-ca31e3b1.patch` | Re-open secure messaging and retry after SW 6988 (sm.c) | ca31e3b1, part of PR #3921, merged 18/11/2026, not released |
| `caramos-0003-epass2003-reestablish-sm-64184620.patch` | The epass2003 side of the same recovery | 64184620, PR #3921, merged, not released |
| `caramos-0004-sm-check-open-on-retry-bf9e8190.patch` | Follow-up: check the result of re-opening | bf9e8190, PR #3921, merged, not released |
| `caramos-0005-epass2003-mscp-pkcs15-emulator-pr3835.patch` | Read the ENTERSAFE-ESPK layout and sign with its keys | PR #3835, **open, not merged** (issue #3834) |

0002 to 0004 are upstream's commits with refreshed line offsets. 0001 is the same change rewritten for 0.25's
`epass2003_pin_cmd()`, which still takes `tries_left` as a parameter. 0005 is the pull request as it applies to
0.25: the `src/libopensc/Makefile.am` source lists and the `pkcs15-syn.h` declaration were edited by hand, and the
unit test and its build glue were left out.

## CaramOS 2.x (Ubuntu 26.04, resolute)

Resolute has 0.27.0~rc1-1, which has none of the five fixes, so all of them are kept: 0002 to 0004 are the same files,
0001 and 0005 are in `series/resolute/patches/` in the form that fits 0.27 (0001 is upstream's commit almost as it is,
because 0.27 has the newer `epass2003_pin_cmd()`). `make source SERIES=resolute` builds `0.27.0~rc1-1caramos1`: higher than
Ubuntu's own, lower than a security update of Ubuntu (`0.27.0~rc1-1ubuntu0.1`), after which it has to be built again.
It was built with upstream's tests, but not yet tried with an emulated token.

## How it was tested

Only with emulated tokens, on CaramOS 1.5.2 VMs, with the emulator and the report in
`reports/Ký số CaramOS - giả lập token USB.md`:

- a Feitian ePass2003 over USB/IP (096e:080a) with SCP01 secure messaging, in OpenSC's own PKCS#15 layout and in
  the ENTERSAFE-ESPK layout, with a Vietnamese CA's ATR;
- stock 0.25: the ESPK token is "token not recognized"; with this package it lists its certificates and signs
  through Ký số CaramOS;
- the PKCS#15-layout token still signs RSA and EC; the token flags show "user PIN count low", "final user PIN try"
  and "user PIN locked";
- two programs on one token: the second program's session no longer breaks the first one's signature.

Not tested yet: a real token of any Vietnamese CA. Test one (VNPT, Viettel or MISA) before saying they are supported.

Known gap: on ESPK tokens the PIN flags still do not appear. The driver reads the maximum tries from
`3F00/5015/9F00`, which ESPK tokens do not have, so the info query fails after reading the counter.

## When to drop this package

Drop it when an OpenSC that contains all five fixes reaches Ubuntu 24.04 (an SRU or a backport), or move this
recipe onto the first upstream release that has them. As of 29/11/2026 none does: 0.27.1 (31/03/2026) is the latest
release, and #3835 is not merged. An Ubuntu update of opensc (0.25.0~rc1-1ubuntu0.3 or later) sorts higher than this
package and replaces it on users' machines; then rebuild this recipe on top of that update (`UBUNTU_VERSION`,
`VERSION`, the SHA-256 pins) or drop it.

## Rebuild

```
make source   # fetch Ubuntu's source from Launchpad (SHA-256 pinned), add the patches, build build/*.dsc
make deb      # build the .debs from that source package in ubuntu:24.04 (build/debs/); DEB_BUILD_EXTRA=nocheck by default
make upload-test  # HEAD to the test PPA: checks, builds, signs, sends (tools/release/README.md)
make upload       # the same to the main PPA, after the test PPA; asks to type the version
make clean    # remove build/
```

`make source` runs `dpkg-buildpackage -S -sa -d -us -uc -nc` in a container. `dpkg-source -b` applies every patch
of the series and stops on any that does not apply. `-sa` puts Ubuntu's own `opensc_0.25.0~rc1.orig.tar.gz` in
the upload, the same file as in the Ubuntu archive.
