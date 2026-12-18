"""The CaramOS apps' icons (owner 18/12): one raster picture per app, a squircle tile with a white glyph, made at
512 x 512 px with the background removed. This script makes the hicolor PNGs every package ships from those
512 px pictures:

    python3 assets/app-icons/make.py SRC [APP_CENTER_DIR]

SRC holds <short name>.png (below, 512 x 512 RGBA). The 512 px file in each package is itself such a picture, so a
package's 512x512 folder can be SRC again. APP_CENTER_DIR is a checkout of VN-Linux-Family/CaramOS-app-center (the
submodule packages/caramos-app-center): its own icon and the App Center catalog's pictures of CaramOS Business and
Ký số are made there.

Smaller sizes: LANCZOS from 512 px, and a mild sharpening up to 32 px, where LANCZOS alone blurs the glyph."""
import pathlib
import sys

from PIL import Image, ImageFilter

SIZES = (16, 24, 32, 48, 64, 128, 256, 512)
# The tile fills 474 of 512 px, 19 px free on each side; some pictures came with the tile up to the edges.
TILE, MARGIN = 474, 19
# short name: (package folder, icon name)
ICONS = {
    "customize": ("packages/caramos-ota", "caramos-customize"),
    "driver-check": ("packages/caramos-ota", "caramos-driver-check"),
    "help": ("packages/caramos-ota", "caramos-help"),
    "lab": ("packages/caramos-ota", "caramos-lab"),
    "print-queue": ("packages/caramos-ota", "caramos-print-queue"),
    "restore-look": ("packages/caramos-ota", "caramos-restore-look"),
    "timed-screenshot": ("packages/caramos-ota", "caramos-timed-screenshot"),
    "update-center": ("packages/caramos-ota", "caramos-update-center"),
    "windows-transfer": ("packages/caramos-ota", "caramos-windows-transfer"),
    "business": ("packages/caramos-business", "caramos-business"),
    "ky-so": ("packages/caramos-ky-so", "caramos-ky-so"),
    "ky-so-check": ("packages/caramos-ky-so", "caramos-ky-so-check"),
    "app-center": (None, "caramos-app-center"),
}
# The App Center catalog's pictures (usr/share/caramos-app-center/icons, 128 px as the others there).
CATALOG = {"business": "caramos-business", "ky-so": "caramos-ky-so"}
ROOT = pathlib.Path(__file__).resolve().parents[2]


def master(path):
    image = Image.open(path).convert("RGBA")
    if image.size != (512, 512):
        raise SystemExit(f"{path}: {image.size}, not 512 x 512")
    if image.getbbox() == (0, 0, 512, 512):  # the tile up to the edges: the same size as the others
        tile = image.resize((TILE, TILE), Image.LANCZOS)
        image = Image.new("RGBA", (512, 512), (0, 0, 0, 0))
        image.alpha_composite(tile, (MARGIN, MARGIN))
    return image


def scaled(image, size):
    if size == image.width:
        return image.copy()
    small = image.resize((size, size), Image.LANCZOS)
    if size <= 32:
        alpha = small.getchannel("A")
        small = small.convert("RGB").filter(ImageFilter.UnsharpMask(radius=0.6, percent=70, threshold=0))
        small.putalpha(alpha)
    return small


def write(image, folder, name):
    for size in SIZES:
        out = folder / f"usr/share/icons/hicolor/{size}x{size}/apps/{name}.png"
        out.parent.mkdir(parents=True, exist_ok=True)
        scaled(image, size).save(out, optimize=True)


def main():
    src = pathlib.Path(sys.argv[1])
    app_center = pathlib.Path(sys.argv[2]) if len(sys.argv) > 2 else None
    for short, (package, name) in ICONS.items():
        path = src / f"{short}.png"
        if not path.is_file():
            path = src / f"{name}.png"
        image = master(path)
        if package:
            write(image, ROOT / package, name)
        elif app_center:
            write(image, app_center, name)
        if app_center and short in CATALOG:
            scaled(image, 128).save(app_center / f"usr/share/caramos-app-center/icons/{CATALOG[short]}.png", optimize=True)
    print(len(ICONS))


if __name__ == "__main__":
    main()
