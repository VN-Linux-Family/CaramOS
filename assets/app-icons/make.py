"""The CaramOS apps' icons: one rounded plate (App Center's and Driver Check's: 112 x 108, rx 26, a 4 px darker
edge under it, a soft shine on top), each app its own colour, a white drawing in the middle."""
import pathlib, sys

PLATE = """<svg xmlns="http://www.w3.org/2000/svg" width="128" height="128" viewBox="0 0 128 128">
<!-- {comment} -->
  <defs>
    <linearGradient id="plate" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0" stop-color="{top}"/><stop offset="1" stop-color="{bottom}"/>
    </linearGradient>
    <linearGradient id="shine" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0" stop-color="#fff" stop-opacity=".22"/><stop offset=".5" stop-color="#fff" stop-opacity="0"/>
    </linearGradient>
    <filter id="lift" x="-20%" y="-20%" width="140%" height="150%">
      <feDropShadow dx="0" dy="1.5" stdDeviation="1.6" flood-color="#000" flood-opacity=".22"/>
    </filter>
  </defs>
  <rect x="8" y="12" width="112" height="108" rx="26" fill="{edge}"/>
  <rect x="8" y="8" width="112" height="108" rx="26" fill="url(#plate)"/>
  <rect x="8.5" y="8.5" width="111" height="107" rx="25.5" fill="url(#shine)"/>
  <g filter="url(#lift)">{glyph}</g>
</svg>
"""
W = "#fff"

def star(cx, cy, s, hole):
    """The CaramOS starfruit (as in the App Center icon), s = scale of a 100-unit petal."""
    petals = "".join(f'<path transform="rotate({a})" d="M0,0 Q50,-35 0,-100 -50,-35 0,0"/>' for a in range(0, 360, 72))
    seeds = "".join(f'<path transform="rotate({a})" d="m0,-50 q10,20 0,40 -10,-20 0,-40"/>' for a in range(0, 360, 72))
    return (f'<g transform="translate({cx} {cy}) scale({s})"><g fill="#fff" stroke="#fff" stroke-width="5" '
            f'stroke-linejoin="round">{petals}</g><g fill="{hole}">{seeds}</g></g>')

ICONS = {
 # name: (comment, top, bottom, edge, glyph)
 "caramos-customize": ("CaramOS Looks: a white shirt (the look you wear) on the indigo plate",
   "#7c87f2", "#4a52c9", "#363d9e",
   '<path d="M50 30 L35 36 L24 52 L36 60 L41 54 V94 a4 4 0 0 0 4 4 H83 a4 4 0 0 0 4 -4 V54 L92 60 L104 52 L93 36 L78 30 '
   'C76 38 71 42 64 42 C57 42 52 38 50 30 Z" fill="#fff" stroke="#fff" stroke-width="3" stroke-linejoin="round"/>'
   + star(64, 72, 0.17, "#fff").replace('fill="#fff" stroke="#fff"', 'fill="#5a63d8" stroke="#5a63d8"', 1)),
 "caramos-help": ("CaramOS Feedback & Help: a white speech bubble with a question mark on the coral plate",
   "#f27a68", "#cc4a37", "#a3382a",
   '<path d="M38 30 H90 a12 12 0 0 1 12 12 V72 a12 12 0 0 1 -12 12 H62 L46 97 V84 H38 a12 12 0 0 1 -12 -12 V42 a12 12 0 0 1 12 -12 Z" '
   'fill="#fff" stroke="#fff" stroke-width="2" stroke-linejoin="round"/>'
   '<path d="M55 49 a9 9 0 1 1 13 8 c-3 1.6 -4 3.4 -4 6.5" fill="none" stroke="#cc4a37" stroke-width="6.5" stroke-linecap="round"/>'
   '<circle cx="64" cy="73.5" r="4" fill="#cc4a37"/>'),
 "caramos-lab": ("CaramOS Computer Lab: a teacher's screen above two pupils' screens on the blue plate",
   "#5a9cf0", "#2a64c0", "#1f4c96",
   '<rect x="40" y="27" width="48" height="32" rx="5" fill="#fff"/><rect x="58" y="59" width="12" height="5" fill="#fff"/>'
   '<rect x="52" y="63" width="24" height="4" rx="2" fill="#fff"/>'
   '<rect x="26" y="74" width="32" height="21" rx="4" fill="#fff"/><rect x="70" y="74" width="32" height="21" rx="4" fill="#fff"/>'
   '<path d="M42 74 V68 H86 V74" fill="none" stroke="#fff" stroke-width="3.5" stroke-linejoin="round"/>'),
 "caramos-print-queue": ("CaramOS Print Queue: a white printer with its page on the slate plate",
   "#7a8aa2", "#46546a", "#353f50",
   '<rect x="44" y="26" width="40" height="22" rx="3" fill="#fff"/>'
   '<rect x="26" y="44" width="76" height="34" rx="9" fill="#fff"/>'
   '<rect x="42" y="66" width="44" height="32" rx="3" fill="#fff" stroke="#46546a" stroke-width="4"/>'
   '<path d="M50 77 H78 M50 86 H70" stroke="#46546a" stroke-width="4" stroke-linecap="round"/>'
   '<circle cx="90" cy="55" r="3.5" fill="#46546a"/>'),
 "caramos-windows-transfer": ("CaramOS Windows Data Transfer: a Windows window, an arrow, a folder, on the sky plate",
   "#46b2e8", "#1a78b8", "#145d8f",
   '<g transform="translate(64.5 62) scale(1.04) translate(-65.5 -57.5)">'
   '<g fill="#fff"><rect x="24" y="40" width="15" height="15" rx="2.5"/><rect x="42" y="40" width="15" height="15" rx="2.5"/>'
   '<rect x="24" y="58" width="15" height="15" rx="2.5"/><rect x="42" y="58" width="15" height="15" rx="2.5"/></g>'
   '<path d="M62 56.5 H78 M72 49 L80 56.5 L72 64" fill="none" stroke="#fff" stroke-width="6" stroke-linecap="round" stroke-linejoin="round"/>'
   '<path d="M84 44 H92 l4 4 H104 a3 3 0 0 1 3 3 V72 a3 3 0 0 1 -3 3 H84 a3 3 0 0 1 -3 -3 V47 a3 3 0 0 1 3 -3 Z" fill="#fff"/></g>'),
 "caramos-timed-screenshot": ("CaramOS Screenshot in 5 seconds: a frame's corners round a 5 on the rose plate",
   "#ef7bb4", "#c2427f", "#9a3365",
   '<path d="M30 46 V36 a6 6 0 0 1 6 -6 H46 M82 30 H92 a6 6 0 0 1 6 6 V46 M98 78 V88 a6 6 0 0 1 -6 6 H82 M46 94 H36 a6 6 0 0 1 -6 -6 V78" '
   'fill="none" stroke="#fff" stroke-width="7" stroke-linecap="round" stroke-linejoin="round"/>'
   '<path d="M74 43 H56 L54 61 C58 58 63 57.5 67 59 C76 62 76 77 66 80 C60 82 55 80 52 76" fill="none" stroke="#fff" stroke-width="7" stroke-linecap="round" stroke-linejoin="round"/>'),
 "caramos-restore-look": ("Restore the CaramOS look: the starfruit inside an arrow that turns back, on the CaramOS green plate",
   "#5aa878", "#2f7049", "#1f4f33",
   '<path d="M38 50 A30 30 0 1 1 36 76" fill="none" stroke="#fff" stroke-width="8" stroke-linecap="round"/>'
   '<path d="M26 40 L38 56 L50 41 Z" fill="#fff" stroke="#fff" stroke-width="3" stroke-linejoin="round"/>'
   + star(66, 63, 0.17, "#2f7049")),
 "caramos-business": ("CaramOS Business: a briefcase with the starfruit on its front, on the forest green plate",
   "#3f8a5e", "#1f5a38", "#16422a",
   '<path d="M50 42 V36 a7 7 0 0 1 7 -7 h14 a7 7 0 0 1 7 7 V42" fill="none" stroke="#fff" stroke-width="6.5" stroke-linejoin="round"/>'
   '<rect x="24" y="41" width="80" height="55" rx="11" fill="#fff"/>'
   '<path d="M24 62 H104" stroke="#1f5a38" stroke-width="3" opacity=".35"/>'
   + star(64, 69, 0.16, "#fff").replace('fill="#fff" stroke="#fff"', 'fill="#f9a825" stroke="#f9a825"', 1)),
 "caramos-ky-so": ("CaramOS Digital Signing (Ký số): a pen nib signing a line, on the gold plate",
   "#f2b934", "#c78400", "#9a6600",
   '<path d="M64 24 L84 50 L74 80 H54 L44 50 Z" fill="#fff" stroke="#fff" stroke-width="3" stroke-linejoin="round"/>'
   '<path d="M64 46 V64" stroke="#c78400" stroke-width="4.5" stroke-linecap="round"/><circle cx="64" cy="66" r="4.5" fill="#c78400"/>'
   '<rect x="53" y="82" width="22" height="9" rx="2.5" fill="#fff"/>'
   '<path d="M28 100 C40 92 48 104 60 98" fill="none" stroke="#fff" stroke-width="4.5" stroke-linecap="round"/>'),
 "caramos-ky-so-check": ("CaramOS signature check: a seal with a check mark, on the gold plate",
   "#f2b934", "#c78400", "#9a6600",
   '<path d="M64 24 L73 31 L84 30 L88 41 L98 47 L95 58 L100 68 L91 75 L89 86 L78 87 L70 96 L64 91 L58 96 L50 87 L39 86 L37 75 L28 68 L33 58 L30 47 L40 41 L44 30 L55 31 Z" '
   'fill="#fff" stroke="#fff" stroke-width="4" stroke-linejoin="round" transform="translate(0 -2)"/>'
   '<path d="M50 61 L60 71 L79 51" fill="none" stroke="#c78400" stroke-width="8" stroke-linecap="round" stroke-linejoin="round"/>'),
}

out = pathlib.Path(sys.argv[1])
out.mkdir(parents=True, exist_ok=True)
for name, (comment, top, bottom, edge, glyph) in ICONS.items():
    (out / f"{name}.svg").write_text(PLATE.format(comment=comment, top=top, bottom=bottom, edge=edge, glyph=glyph))
print(len(ICONS))
