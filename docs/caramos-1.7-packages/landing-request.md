# What CaramOS 1.7.0 needs from the landing

For the author of the landing, `VN-Linux-Family/caramos-landing` (caramos.vietnamlinuxfamily.net). Written on 23/12/2026 against its `main` at `2b97cfe` (22/12/2026). This page is complete in itself. The contracts in it are copied from [plan-phase-4a-engine.md](plan-phase-4a-engine.md) ("HTTP contract with the landing") and [plan-phase-4a-release.md](plan-phase-4a-release.md) (Task 5); a change is made there and here together.

**Why.** From 1.7.0 on, a computer asks the site before it takes a new CaramOS version: "at how many percent is this release?" Each computer has a fixed number from 0 to 99 and updates when its number is below the percentage. This is how a risky release goes to 5% of the computers first, and how a bad one is stopped with 0%.

| Part | What | Needed |
|---|---|---|
| 1 | `GET /api/rollout`, the percentages on `/quan-tri`, seven new codes, the statistics page, one text | **live before 1.7.0.** 1.7.0 is not released without it |
| 2 | `POST /api/rollout` for the upload command | live before the first handover release (1.7.0.n, which moves computers in use to packages). Not for 1.7.0 |
| 3 | How it is accepted, and what the landing does on the release day | with part 1; the release day later |

**Going live needs the owner's OK, in the landing's repository.** A preview does not.

Names such as TC-REP-07 are test cases in [qa.md](qa.md), in Vietnamese; what they ask is written out here.

## 1. Needed before 1.7.0

### 1.1 `GET /api/rollout?release=<release>`

| Part | Rule |
|---|---|
| Address | `https://caramos.vietnamlinuxfamily.net/api/rollout` (set in Task 14; `CARAMOS_OTA_ROLLOUT_URL` replaces it on test machines) |
| `release` | `^\d{1,3}(\.\d{1,3}){1,3}(~test\d{1,4})?$`, for example `1.7.0.2` or `1.7.0~test5`. The Debian revision is never sent |
| Request headers | `User-Agent: caramos-ota`, `Accept: application/json`. No cookie, no id, nothing about the computer |
| Answer | Status 200, JSON of at most 4096 bytes: `{"schema": 1, "release": "1.7.0.2", "percent": 5}`. `release` repeats the one asked; `percent` is a whole JSON number from 0 to 100. Other fields are ignored |
| No row for the release | The same answer with `"percent": 100` |
| Bad `release` | Status 400 |
| The database or anything else fails | Status 500 or 503. Never a made-up 100 or 0 |
| Caching | `Cache-Control: no-store`, and no cache at the edge: a change on `/quan-tri` is seen within one minute |
| Redirects | None: caramos-ota does not follow them |
| Speed | Within 3 seconds. caramos-ota gives up after 10 seconds without a byte, 20 in all |

Checked on 22/12: the address answers 404 with an HTML page today. caramos-ota reads that as "no usable answer", and computers then wait up to 14 days. That is why this part comes first.

Notes for the code:
- **No row and a failed query are two different things.** No row is 100. A missing `DB` binding, a missing table or an exception from D1 is 500 or 503, so the query needs a `try`. A made-up 100 would open a release that was stopped.
- The release is compared as text, exactly as asked: `1.7.0` and `1.7.0.0` are two releases. A missing, empty or malformed `release` is 400, not 100.
- Any other method answers 405, as `/api/thong-bao` does. `POST` too, until part 2 is there.
- "No cache at the edge" also means: no cache rule in Cloudflare's settings that takes in `/api/`.
- Nothing about the asking computer is stored: no address, no count.

### 1.2 The percentages on `/quan-tri`

A section "Tỷ lệ phát hành" beside the notices, behind the same sign-in, with the same rules for a `POST` (`fromThisSite`):

- **Set, change and delete** the percentage of a release. The release follows the rule in 1.1; the percentage is a whole number from 0 to 100, checked on the server. **An empty field is an error, never 0:** in JavaScript `Number('')` is 0, and 0 stops a release.
- **Who and when.** Each row shows who changed it last and when, in Vietnam time. Deleting is a change too, so a list of the latest changes keeps it: release, old and new percentage, who, when. "Who" is the account that is signed in (there is one today); a row made by part 2 says "lệnh tải lên".
- **Deleting a row opens the release to every computer,** also one that was stopped, because no row means 100%. The page says so and asks once more before it deletes, for example: "Xóa dòng này thì mọi máy đều nhận bản 1.7.0.2. Muốn dừng thì đặt 0%." The pages have no script, so the question is a page of its own.
- The page says what a number does: 0% dừng, 100% mọi máy, bản không có dòng là 100%.
- It can be used in a hurry, from a phone: this is the emergency stop. From opening the page to 0% saved is a matter of a minute, and the new number is out one minute later.

1.7.0 itself gets no row, nor does an ordinary hotfix. Only handover releases do, and a release that has to be stopped.

The table is a new migration (`percent INTEGER`, with a `CHECK` for 0 to 100). Apply it to a database before the code that reads it is deployed there.

### 1.3 Seven new codes in `/api/active`

**`POST /api/active`** keeps its fields (`stats.py`). `wait` may now also be `rollout`, `rollout-unreachable`, `not-published`, `not-downloaded`, `ppa-disabled`, `held` or `boot-fat` (added on 23/12/2026), each stored under its own name. The landing answers 204 to an unknown code too and stores it as `other`, so only the statistics page shows that a code is missing (TC-REP-07).

The fields are the ones of today (`id`, `version`, `edition`, `setting`, `role`, `org`, `wait`); `stats.py` is caramos-ota's side of it.

From 1.7.0.1 there are two more, `half-installed` and `up-byhand`. Proposed words: "Máy còn phần mềm khác cài dở" and "Máy tự lên Mint 27 bằng công cụ của Mint". Until the site knows them, they are stored as `other`.

In the landing: the seven go into `WAITS` in `server/active.js`. The column `wait` takes them as it is (migration 0007), so no migration is needed. The comment at the top of that file says what the id is made of; from 1.7.0 that is `/etc/machine-id`, the permanent address of a network card, the UTC day and the fixed word.

### 1.4 The statistics page: computers per code (TC-REP-06)

- **One line per code with the number of computers,** for the newest day, whatever version they run. Today's table counts per version and code; it may stay beside it.
- Each new code has its words in `WAIT` (`server/stats.js`), like the others. Proposed:

| Code | On the page |
|---|---|
| `rollout` | Chưa tới lượt nhận bản mới |
| `rollout-unreachable` | Chưa hỏi được trang CaramOS |
| `not-published` | Bản mới chưa sẵn sàng để tải |
| `not-downloaded` | Chưa tải xong bản mới |
| `ppa-disabled` | Nguồn cập nhật của CaramOS đang bị tắt |
| `held` | Có gói đang bị giữ ở bản cũ (apt-mark hold) |
| `boot-fat` | Phân vùng khởi động (/boot) có định dạng FAT |

On the release day two of these lines are watched for two days: `failed` and `rollout-unreachable`.

### 1.5 The text about the daily count

What the site has to say, because it changes with 1.7.0: the daily number is made from the machine id **and** a network card's address, and still changes every day. The reason: computers of a lab that were installed from one disk image have one machine id and counted as one.

Today the site speaks of the count only in the notes of 1.5.2, 1.5.4.1 and 1.5.4.2 (`src/content.js`). Those stay: they are true of those versions. The new sentence needs a lasting place that is live before 1.7.0, for example a question on the page with the frequent questions. Links such as `/#hoi-5` count the questions, so it goes where it moves none of them. A draft, each language written on its own; the wording is the landing's and the owner's:

> **CaramOS có đếm số máy đang dùng không?**
> Có. Mỗi ngày một lần, máy báo cho trang CaramOS rằng máy đang được dùng. Máy gửi một mã số đổi mỗi ngày, phiên bản, bản Cinnamon hay Xfce, và cho biết máy có thuộc Phòng máy hay CaramOS Doanh nghiệp không. Nếu có, máy gửi thêm vai trò của máy và một mã nhóm, mã này cũng đổi mỗi ngày. Có bản mới mà chưa cài được thì máy gửi kèm lý do. Từ bản 1.7.0, mã số được tính từ mã máy (machine-id) và địa chỉ của một card mạng, để các máy cài từ cùng một bản sao không bị đếm thành một. Máy không gửi hai thứ đó, và chỉ nhìn mã số thì không tìm ngược ra được. Muốn tắt thì chạy `sudo caramos-ota --stats off`.

> **Does CaramOS count the computers that use it?**
> Yes. Once a day your computer tells the CaramOS site that it is in use. It sends a number that changes every day, its version, its edition (Cinnamon or Xfce), and whether it belongs to a Computer Lab or to CaramOS Business. If it does, it adds its role there and a group number, which also changes daily. When a new version could not be installed, it says why. Since 1.7.0 the daily number is made from the machine ID and the address of a network card, so that computers cloned from one disk image are counted one by one. Neither of the two is sent, and neither can be read back from the number alone. To turn this off, run `sudo caramos-ota --stats off`.

## 2. Needed before the first handover release, not for 1.7.0

The upload command creates the 5% row of a handover release before it uploads anything, and stops if it cannot.

`POST /api/rollout`, `Authorization: Bearer <token>`, body `{"schema": 1, "release": "1.7.0.2", "percent": 5}`.
- 201 with the same three fields: created. 409 with `{"schema": 1, "release": …, "percent": <now>}`: there is one, unchanged. 401: wrong token. 400: anything else, also `percent` other than 5. The row appears on `/quan-tri` as made by "lệnh tải lên".
- **The token can do only this:** create a 5% row for a release that has none. It cannot change, raise, stop or delete a row, so a stolen one opens nothing to anybody. The landing keeps it as a secret of its deployment; the person who uploads keeps it in `~/.config/caramos-release/rollout-token`, mode 600.

Notes for the code, beyond the contract:
- `release` follows the rule in 1.1. The answers have `Cache-Control: no-store`, and there is no redirect.
- The token is compared first, in constant time (`sameText`), so a request without it learns nothing about the rows. **Without the secret in the deployment every request is 401.**
- A row is made in one statement that leaves an existing one alone (`INSERT … ON CONFLICT DO NOTHING`), so two requests at once cannot both create it.
- When the database fails: 500 or 503. The upload command stops at anything but the answers above.
- After a 201, `GET` says 5 within one minute; the upload command waits for it.
- What a stolen token can still do: hold a release without a row back to 5%. Nothing is opened by it, the row is seen on `/quan-tri` and deleted there, and the token is replaced.

**Secrets.** Only names stand here; no value goes into a file, an issue, a pull request or a chat.

| Name | Where | For |
|---|---|---|
| `ROLLOUT_TOKEN` (new; a proposal, the name is the landing's) | secret of the deployment | part 2. At least 32 random bytes, in no other use |
| `~/.config/caramos-release/rollout-token`, mode 600 | the computer of the person who uploads | the same value |
| `ADMIN_USER`, `ADMIN_PASSWORD_HASH`, `ADMIN_SESSION_SECRET`, `STATS_KEY` | exist | a preview needs its own values, or `/quan-tri` and `/thong-ke/…` answer 404 there |

## 3. How it is accepted

### 3.1 A preview with a database of its own

`wrangler.json` names one D1 database for everything, so a preview may write into the real one. Reports sent to such a preview are counted as real computers. So first:

1. Give previews a D1 database of their own: `env.preview` in `wrangler.json`, or the preview bindings in the project's settings. Per [Cloudflare's documentation](https://developers.cloudflare.com/pages/functions/wrangler-configuration/), an environment that overrides one binding has to name all of them again.
2. Apply every migration to it, and set the preview's own secrets (the table above).
3. **Look before anything is sent:** `/thong-ke/<the preview's key>` of the preview shows no downloads and no computers. When it shows the real numbers, it is the real database: stop.

The preview must answer without a login page in front of it, because the checking program has none.

### 3.2 The checking program, against the preview

`packages/caramos-ota/tests/landing_contract.py` in the CaramOS repository: one file, only Python 3's own modules. In the branch `caramos-1.7-packages`, from the top folder:

1. On the preview's `/quan-tri`, set `1.7.0.2` to 5.
2. Run:

   ```bash
   python3 packages/caramos-ota/tests/landing_contract.py https://<preview> 1.7.0.2 5 --reports --own-database
   ```

   Expected: "The site keeps the contract.", exit 0. Otherwise it prints one line per broken rule. `--own-database` says that somebody has looked (3.1).

The program sees the answers with and without a row, 400 for bad releases, no redirect, `no-store`, 3 seconds, and that each code is accepted. The rest is looked at by hand.

### 3.3 By hand, on the preview

- [ ] **TC-REP-07, the codes:** on the preview's statistics page each of the seven codes has its own line with 1 computer, and "Lý do khác" (`other`) has none. The program cannot see this: the site answers 204 to an unknown code too.
- [ ] **TC-REP-07, the percentage:** change `1.7.0.2` to 25 on `/quan-tri`. Within one minute the address says 25. The same for 0, then for deleted: 100.
- [ ] `/quan-tri` shows who made each of these changes and when, the deletion too. An empty percentage, `-1`, `101`, `5.5` and the release `1.7.0-0caramos1` are refused, and nothing is stored.
- [ ] **TC-REP-06:** the statistics page has the number of computers for each code.
- [ ] The landing's own tests have a `GET` with a D1 that throws: 500 or 503, never 200.

TC-REP-07 also allows a copy on the author's own computer (`yarn dev:api`). Give the program `http://127.0.0.1:8788` then, not `localhost`: only that address needs no `--own-database`. It does not show what Cloudflare's cache does, so the check of the live site counts for that.

### 3.4 The live site

After the owner's OK: the migration first, then the deployment. Then:

1. On `/quan-tri`, set `999.0.0~test1` to 5. No computer ever asks about this release.
2. Run the program **without `--reports`**. It refuses that for the real site, because the made-up computers would be in the real count.

   ```bash
   python3 packages/caramos-ota/tests/landing_contract.py https://caramos.vietnamlinuxfamily.net '999.0.0~test1' 5
   ```

3. Change it to 25, see 25 within one minute, delete it, see 100.
4. `https://caramos.vietnamlinuxfamily.net/api/rollout?release=1.7.0` says 100.

**To send back to the CaramOS session:** the preview's address and that its database is its own, the results of 3.2 and 3.3, the day part 1 went live, and the same for part 2 when it is there. After that CaramOS enters the address in caramos-ota (engine plan, Task 14).

### 3.5 The release day of 1.7.0

**The order.** The CaramOS session says when caramos-ota 1.7.0 can be installed from the PPA and nothing bad has come up. Until then the site goes on offering 1.6.x, although the GitHub Release of 1.7.0 and its ISOs are already there. Then, in the landing:

1. `releaseNotes` (`src/content.js`), with the sentence of 1.5 in them;
2. the preview picture for links, under a new file name;
3. **`VERSION` in `server/release.js` last,** with what belongs to it (`RELEASE_DATE`). It is the download button.

**The way back.** If 1.7.0 has to be stopped, `VERSION` goes back to the 1.6.x that was there before, and this before the next CaramOS tag: the build of that tag asks the site which ISO it must keep.

**`/tai/<edition>` stays as it is,** for `cinnamon` and `xfce`. From 1.7.0 on, the build of a tag reads from it which ISO may not be deleted from R2. It sends `HEAD https://caramos.vietnamlinuxfamily.net/tai/<edition>` without parameters and reads the address of the redirect. So these stay true:
- `HEAD` is answered like `GET`: 302, with `Location: https://download.caramos.vietnamlinuxfamily.net/CaramOS-<VERSION>-<edition>-amd64.iso`, and is not counted;
- it needs no cookie, no script and no browser's name;
- when the file is not on R2, it may go on leading to SourceForge. The build then deletes nothing.

**Two comments are no longer true** once that build is in use: R2 then keeps the ISO that the site offers and those of the two newest releases, not only the newest one. They are in `server/release.js` (above `isoName`) and in `server/downloads.js` (above `onR2`). The code there stays.
