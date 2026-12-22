# Whose text a login message is (/etc/issue, /etc/issue.net): 10-identity.preinst copies a person's text and
# 10-identity.postinst keeps it, and both have to mean the same.

# caramos_login_text PATH FILE, FILE on disk: whether FILE holds a person's own text for PATH: a regular file with
# content that neither CaramOS nor base-files wrote. Where nobody knows (dpkg has no record), it counts as a person's: a
# copy too many is no harm. A file that cannot be read counts as nobody's, because there is nothing to keep.
# - CaramOS wrote one line, `CaramOS <version> \n \l` or `CaramOS <version>`, in every release of 1.x, and the package
#   itself writes `CaramOS` for a moment. The version has the form that caramos-ota accepts (version_metadata.py,
#   _VERSION_RE). A line that only starts with the name, such as `CaramOS phong may 3`, is a person's.
# - base-files wrote what dpkg records, or, when base-files is updated in the same dpkg run, what it recorded a moment
#   ago: a text of which the package has a reference copy (README.md, .originals).
caramos_login_text() {
    local copy md5 recorded
    if [ -L "$2" ] || [ ! -f "$2" ] || [ ! -s "$2" ]; then
        return 1
    fi
    if LC_ALL=C awk '
        NR == 1 { ours = /^CaramOS( [0-9]+(\.[0-9]+)+([-+~][A-Za-z0-9.+:~_-]+)?)?( \\n \\l)?$/ }
        NR > 1 && /[^[:space:]]/ { ours = 0 }
        END { exit !ours }
    ' "$2" 2> /dev/null; then
        return 1
    fi
    md5=$(caramos_md5 "$2" 2> /dev/null) || return 1
    recorded=$(caramos_recorded_md5 base-files "$1") || recorded=
    if [ "$md5" = "$recorded" ]; then
        return 1
    fi
    for copy in "$DPKG_ROOT"/usr/share/caramos/originals/*"$1"; do
        if [ -f "$copy" ] && [ "$(caramos_md5 "$copy")" = "$md5" ]; then
            return 1
        fi
    done
    return 0
}
