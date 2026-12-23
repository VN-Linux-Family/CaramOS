.PHONY: build release clean clean-work clean-cache prepare boot-only overlay customize-only shell repack iso-only quick debug-iso docker-build docker-release docker-clean help

# Những biến người dựng có thể đặt, ví dụ `MINT_EDITION=xfce make build`. sudo bỏ mọi biến không có tên ở đây;
# docker-compose.yml có cùng danh sách, nên dựng trong Docker hay ngoài Docker đều như nhau. CARAMOS_ARTWORK_DEB là
# đường dẫn tính từ thư mục này.
SUDO := sudo --preserve-env=MINT_EDITION,CARAMOS_TEST_N,CARAMOS_ARTWORK_DEB,CARAMOS_NOCHECK,CARAMOS_ISO_ANY

# Một bản phát hành qua đủ các bước kiểm tra. build.sh --release cũng từ chối, nhưng lúc đó số phiên bản đã được ghi vào
# cây mã nguồn; nên make hỏi trước khi ghi.
RELEASE_CHECK := test -z "$(CARAMOS_NOCHECK)$(CARAMOS_ISO_ANY)" || { echo "Bản phát hành phải qua đủ các bước kiểm tra. Hãy bỏ hai biến này rồi chạy lại: unset CARAMOS_NOCHECK CARAMOS_ISO_ANY" >&2; exit 2; }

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
	@echo "CaramOS Build System (ISO Remaster)"
	@echo ""
	@echo "--- Local Build (Chỉ Ubuntu/Mint/Debian) ---"
	@echo "  make build                — Full dev build (lz4), giống hành vi cũ"
	@echo "  make release VERSION=x    — Stamp product version rồi build release ISO"
	@echo "  make clean                — Xoá build/cache/output ISO (giữ Mint ISO)"
	@echo "  Yêu cầu: sudo apt install squashfs-tools xorriso rsync wget curl isolinux gettext"
	@echo ""
	@echo "--- Fast Iteration ---"
	@echo "  make prepare              — Tạo build/squashfs + build/custom để sửa nhanh"
	@echo "  make overlay              — Chỉ copy config/includes.chroot (tệp của ISO, không thuộc gói nào)"
	@echo "  make quick                — Prepare nếu cần → dựng và cài lại các gói → repack squashfs + ISO"
	@echo "  make repack               — Repack squashfs + ISO từ work tree hiện có"
	@echo "  make iso-only             — Chỉ tạo lại ISO, dùng khi sửa build/custom/boot"
	@echo "  make shell                — Vào chroot build/squashfs để test/sửa thủ công"
	@echo "  make boot-only            — Chỉ áp dụng boot config/branding"
	@echo "  make customize-only       — Dựng và cài các gói CaramOS + overlay + hooks"
	@echo "  make clean-work           — Xoá work tree, giữ cache extract"
	@echo "  make clean-cache          — Xoá cache extract/work tree"
	@echo "  make debug-iso            — In trạng thái boot menu/Plymouth để debug"
	@echo ""
	@echo "Workflow nhanh: make build/customize-only lần đầu → test ISO → sửa packages/ → make quick"
	@echo "Chỉ sửa config/includes.chroot thì make overlay rồi make repack là đủ và nhanh hơn"
	@echo ""
	@echo "--- Docker Build (Mọi distro/macOS/Windows) ---"
	@echo "  make docker-build         — Dev build trong Docker"
	@echo "  make docker-release       — Release build trong Docker"
	@echo "  make docker-clean         — Xoá build bằng Docker"
	@echo "  Yêu cầu: Docker + docker compose"
	@echo ""
	@echo "Tham số bổ sung (cho cả 2 loại):"
	@echo "  make [target] ISO=file.iso — Build từ ISO có sẵn"

docker-build:
	@echo "CaramOS Build — Docker Dev mode (lz4, nhanh)"
	docker compose run --rm builder $(SUDO) ./build.sh $(ISO)

docker-release:
	@$(RELEASE_CHECK)
	@test -n "$(VERSION)" || { echo "Usage: make docker-release VERSION=1.0.17" >&2; exit 2; }
	@echo "CaramOS Build — Docker Release $(VERSION) (xz, nhỏ)"
	$(MAKE) -C packages/caramos-ota prepare-release VERSION='$(VERSION)'
	$(MAKE) -C packages/caramos-ota check-release VERSION='$(VERSION)'
	docker compose run --rm builder $(SUDO) ./build.sh --release $(ISO)

docker-clean:
	@echo "CaramOS Build — Docker Clean dọn dẹp"
	docker compose run --rm builder $(SUDO) ./build.sh --clean
