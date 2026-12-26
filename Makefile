.PHONY: build release clean clean-work clean-cache prepare boot-only overlay customize-only shell repack iso-only quick debug-iso docker-build docker-release docker-clean help upload-test tag-release upload-release

# Những biến người dựng có thể đặt, ví dụ `MINT_EDITION=xfce make build`. sudo bỏ mọi biến không có tên ở đây;
# docker-compose.yml có cùng danh sách, nên dựng trong Docker hay ngoài Docker đều như nhau. CARAMOS_ARTWORK_DEB là
# đường dẫn tính từ thư mục này.
SUDO := sudo --preserve-env=MINT_VERSION,MINT_EDITION,CARAMOS_TEST_N,CARAMOS_ARTWORK_DEB,CARAMOS_NOCHECK,CARAMOS_ISO_ANY,CARAMOS_NO_PPA,CARAMOS_BUILD_PPA

# Một bản phát hành qua đủ các bước kiểm tra. build.sh --release cũng từ chối, nhưng lúc đó số phiên bản đã được ghi vào
# cây mã nguồn; nên make hỏi trước khi ghi. make không thấy tệp .env mà Docker Compose đọc, nên docker-release đặt các biến
# này thành rỗng: giá trị đã đặt, kể cả rỗng, được dùng thay cho giá trị trong .env.
RELEASE_CHECK := test -z "$(CARAMOS_NOCHECK)$(CARAMOS_ISO_ANY)$(CARAMOS_NO_PPA)" || { echo "Bản phát hành phải qua đủ các bước kiểm tra. Hãy bỏ các biến này rồi chạy lại: unset CARAMOS_NOCHECK CARAMOS_ISO_ANY CARAMOS_NO_PPA" >&2; exit 2; }

build:
	@echo "CaramOS Build — Dev mode (lz4, nhanh)"
	$(SUDO) ./build.sh $(ISO)

release:
	@$(RELEASE_CHECK)
	@test -n "$(VERSION)" || { echo "Usage: make release VERSION=1.0.17" >&2; exit 2; }
	@echo "CaramOS Build — Release $(VERSION) (xz, nhỏ)"
	$(MAKE) -C packages/caramos-ota prepare-release VERSION='$(VERSION)'
	$(MAKE) -C packages/caramos-ota check-release VERSION='$(VERSION)'
	$(SUDO) ./build.sh --release $(ISO)

prepare:
	@echo "CaramOS Prepare — tạo work tree để sửa/test nhanh"
	$(SUDO) ./build.sh --prepare $(ISO)

boot-only:
	@echo "CaramOS Boot Config — chỉ áp dụng boot branding/debug"
	$(SUDO) ./build.sh --boot-only $(ISO)

overlay:
	@echo "CaramOS Overlay — copy các tệp chỉ dùng cho ISO vào rootfs"
	$(SUDO) ./build.sh --overlay-only $(ISO)

customize-only:
	@echo "CaramOS Customize — dựng và cài các gói + overlay + hooks"
	$(SUDO) ./build.sh --customize-only $(ISO)

shell:
	@echo "CaramOS Shell — vào chroot build/squashfs"
	$(SUDO) ./build.sh --shell $(ISO)

repack:
	@echo "CaramOS Repack — tạo lại squashfs + ISO, giữ work tree"
	$(SUDO) ./build.sh --repack-only $(ISO)

iso-only:
	@echo "CaramOS ISO Only — chỉ tạo lại ISO từ build/custom"
	$(SUDO) ./build.sh --iso-only $(ISO)

quick:
	@echo "CaramOS Quick — dựng lại gói, cài vào work tree có sẵn, đóng ISO"
	$(SUDO) ./build.sh --quick $(ISO)

# A release (tools/release/README.md). The program checks every variable, asks before anything goes to people, and works
# on the last commit. The signing key is the one of packages/caramos-ota/Makefile.
RELEASE_TOOL := python3 -I tools/release/release.py
GPG_KEY ?= $(shell sed -n 's/^GPG_KEY ?= *//p' packages/caramos-ota/Makefile)

upload-test:
	$(RELEASE_TOOL) upload --ppa test --n '$(N)' --key '$(GPG_KEY)' $(if $(SERIES),--series '$(SERIES)') $(if $(filter 1,$(TOGETHER)),--together) $(if $(KNOWN_PATCH_ISSUE),--known-patch-issue '$(KNOWN_PATCH_ISSUE)')

tag-release:
	$(RELEASE_TOOL) tag '$(VERSION)' $(if $(ISO),--iso '$(ISO)') $(if $(MAIN_TAKES),--main-takes '$(MAIN_TAKES)') $(if $(HOME_ISO),--home-iso '$(HOME_ISO)' --home-changes '$(or $(HOME_CHANGES),0)')

upload-release:
	$(RELEASE_TOOL) upload --ppa main --version '$(VERSION)' --key '$(GPG_KEY)' $(if $(MAIN_TAKES),--main-takes '$(MAIN_TAKES)') $(if $(filter 1,$(ANY_HOUR)),--any-hour) $(if $(KNOWN_PATCH_ISSUE),--known-patch-issue '$(KNOWN_PATCH_ISSUE)')

debug-iso:
	@echo "CaramOS Debug ISO — kiểm tra boot menu/Plymouth"
	bash ./scripts/debug_iso.sh $(or $(ISO),CaramOS-0.1-cinnamon-amd64.iso)

clean:
	$(SUDO) ./build.sh --clean

clean-work:
	$(SUDO) ./build.sh --clean-work

clean-cache:
	$(SUDO) ./build.sh --clean-cache

help:
	@echo "CaramOS Build System (ISO Remaster từ các gói .deb của CaramOS)"
	@echo ""
	@echo "--- Local Build (Chỉ Ubuntu/Mint/Debian) ---"
	@echo "  make build                — Dựng đầy đủ bản dev (lz4), xong thì xoá build/"
	@echo "  make release VERSION=x    — Đóng số phiên bản rồi dựng ISO phát hành (xz)"
	@echo "  make clean                — Xoá build/cache/output ISO (giữ Mint ISO)"
	@echo "  build.sh tự cài công cụ còn thiếu (squashfs-tools, xorriso, debhelper...)"
	@echo ""
	@echo "--- Sửa và thử nhanh ---"
	@echo "  make prepare              — Tạo build/squashfs + build/custom để sửa nhanh"
	@echo "  make quick                — Prepare nếu cần → dựng và cài lại mọi gói → overlay, hooks → repack (vài phút)"
	@echo "  make overlay              — Chỉ copy config/includes.chroot (tệp của ISO, không thuộc gói nào)"
	@echo "  make repack               — Repack squashfs + ISO từ work tree hiện có"
	@echo "  make iso-only             — Chỉ tạo lại ISO, dùng khi sửa build/custom/boot"
	@echo "  make shell                — Vào chroot build/squashfs để test/sửa thủ công"
	@echo "  make boot-only            — Chỉ áp dụng boot config/branding"
	@echo "  make customize-only       — Dựng và cài các gói CaramOS + overlay + hooks, không repack"
	@echo "  make clean-work           — Xoá work tree, giữ cache extract"
	@echo "  make clean-cache          — Xoá cache extract/work tree"
	@echo "  make debug-iso            — In trạng thái boot menu/Plymouth để debug"
	@echo ""
	@echo "Sửa một gói trong packages/ (mặc định, panel, theme, ứng dụng có sẵn): make quick"
	@echo "Ứng dụng thêm vào danh sách có sẵn cũng được cài trên máy đang chạy bằng gói, ở lần cập nhật sau"
	@echo "Chỉ sửa một tệp trong config/includes.chroot (phiên chạy thử, trình cài đặt): make overlay rồi make repack; lần đầu thì make quick"
	@echo ""
	@echo "--- Docker Build (Mọi distro/macOS/Windows) ---"
	@echo "  make docker-build         — Dev build trong Docker"
	@echo "  make docker-release       — Release build trong Docker"
	@echo "  make docker-clean         — Xoá build bằng Docker"
	@echo "  Yêu cầu: Docker + docker compose"
	@echo ""
	@echo "--- Phát hành (tools/release/README.md) ---"
	@echo "  make upload-test N=<n>    — Đưa cả bộ gói lên PPA thử, theo thứ tự"
	@echo "  make tag-release VERSION=x [ISO=1] — Kiểm tra rồi gắn tag cho bản phát hành"
	@echo "  make upload-release VERSION=x [ANY_HOUR=1] — Đưa cả bộ gói lên PPA chính, hỏi lại trước caramos-ota"
	@echo ""
	@echo "Tham số bổ sung (cho cả 2 loại):"
	@echo "  make [target] ISO=file.iso — Build từ ISO Mint có sẵn (phải đúng SHA-256 trong scripts/config.sh)"
	@echo "  MINT_VERSION=27 make [target] — CaramOS 2.x trên Linux Mint 27; không đặt thì là Mint 22.3"
	@echo "  MINT_EDITION=xfce make [target] — Bản Xfce; trước đó chạy trên máy mình (cần Docker):"
	@echo "      make -C packages/xfce4-caramos-plugin deb, và make -C packages/caramos-gtk-trim deb, make -C packages/xfce4-panel deb khi hai gói này chưa phát hành"
	@echo "  CARAMOS_BUILD_PPA=test — Chỉ cho 2.x: lúc dựng lấy gói lẻ từ PPA thử, khi PPA chính chưa có gói của bản này"
	@echo "  CARAMOS_TEST_N: để trống. Bản dựng từ nhánh tự đóng số thử ~test0; số khác chỉ cho ISO đi cùng một lần tải lên PPA thử"

docker-build:
	@echo "CaramOS Build — Docker Dev mode (lz4, nhanh)"
	docker compose run --rm builder $(SUDO) ./build.sh $(ISO)

docker-release:
	@$(RELEASE_CHECK)
	@test -n "$(VERSION)" || { echo "Usage: make docker-release VERSION=1.0.17" >&2; exit 2; }
	@echo "CaramOS Build — Docker Release $(VERSION) (xz, nhỏ)"
	$(MAKE) -C packages/caramos-ota prepare-release VERSION='$(VERSION)'
	$(MAKE) -C packages/caramos-ota check-release VERSION='$(VERSION)'
	CARAMOS_NOCHECK= CARAMOS_ISO_ANY= CARAMOS_NO_PPA= docker compose run --rm builder $(SUDO) ./build.sh --release $(ISO)

docker-clean:
	@echo "CaramOS Build — Docker Clean dọn dẹp"
	docker compose run --rm builder $(SUDO) ./build.sh --clean
