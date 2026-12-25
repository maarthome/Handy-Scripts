#!/usr/bin/env bash
# lv2-dedupe-CLAUDE.sh
#
# Finds LV2 plugins that are installed twice (the same plugin URI in more than one *.lv2 bundle directory)
# and removes the OLDEST bundle directory. Everything that is removed is first put in ONE backup archive:
#   /OLD_PLUGINS.tar.gz        (paths inside the archive are relative to /, restore with: sudo tar -xzf /OLD_PLUGINS.tar.gz -C /)
#
# Safety rule: if any file in the directory that would be removed has the same date and time as, or is newer than,
# the matching file in the directory that is kept, nothing is removed automatically. The content of both
# directories is listed (kept one first) and you choose: remove the old one / remove the other one / no action.
#
# Usage:  ./lv2-dedupe-CLAUDE.sh [-n] [LV2 DIRECTORY ...]
#   -n   dry run: show what would happen, change nothing (also never asks, conflicts count as "no action")
#   default directories (plugin folders only, $LV2_PATH is not used): /usr/lib/lv2, /usr/lib/<arch>/lv2,
#   /usr/local/lib/lv2, /usr/local/lib/<arch>/lv2, ~/.lv2, /zynthian/zynthian-plugins/lv2
#   BACKUP=/path/file.tar.gz   use another backup file (default /OLD_PLUGINS.tar.gz)

set -u
ORIG_ARGS=("$@")
BACKUP="${BACKUP:-/OLD_PLUGINS.tar.gz}"
PROMPT_IN="${PROMPT_IN:-/dev/tty}"      # where answers are read from (testing only)
DRY=0

while getopts "nh" opt; do
    case "$opt" in
        n) DRY=1 ;;
        *) sed -n '2,19p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
    esac
done
shift $((OPTIND - 1))

# ---------------------------------------------------------------------------------------------------------------
# Colours (only on a terminal, off when NO_COLOR is set): executables green, newest files orange,
# dates and times in those lines bright blue
if [ -t 1 ] && [ -z "${NO_COLOR:-}" ]; then
    GREEN=$'\033[1;32m'; ORANGE=$'\033[38;5;208m'; BLUE=$'\033[1;94m'; RESET=$'\033[0m'
else
    GREEN=''; ORANGE=''; BLUE=''; RESET=''
fi
say()  { printf '\r\033[K%s\n' "$*"; }
# cline COLOUR PREFIX INFO : a coloured line whose date and time (first 19 characters of INFO) are bright blue
cline() { say "$1$2${BLUE}${3:0:19}$1${3:19}${RESET}"; }
bar()  {  # bar CURRENT TOTAL LABEL
    local cur=$1 tot=$2 label=$3 w=30 f
    [ "$tot" -lt 1 ] && tot=1
    f=$((cur * w / tot))
    printf '\r\033[K[%s%s] %3d%%  %s' "$(printf '%*s' "$f" '' | tr ' ' '#')" "$(printf '%*s' "$((w - f))" '' | tr ' ' '.')" \
        "$((cur * 100 / tot))" "$label"
}

# Removing and writing / needs root: restart through sudo when needed
if [ "$DRY" -eq 0 ] && [ "$(id -u)" -ne 0 ]; then
    say "Root rights are needed (backup in /, removal in system folders): restarting with sudo..."
    exec sudo -E "$0" "${ORIG_ARGS[@]}"
fi

REAL_USER="${SUDO_USER:-${USER:-root}}"
REAL_HOME="$(getent passwd "$REAL_USER" | cut -d: -f6)"
[ -z "$REAL_HOME" ] && REAL_HOME="$HOME"

# ---------------------------------------------------------------------------------------------------------------
# 1. Directories to search
DIRS=()
if [ "$#" -gt 0 ]; then
    DIRS=("$@")
else
    # Only real plugin folders. $LV2_PATH is NOT used: on the Zynthian it also lists preset, widget and
    # UI folders, which are no plugin directories.
    MA="$(uname -m)-linux-gnu"
    DIRS=(/usr/lib/lv2 "/usr/lib/$MA/lv2" /usr/local/lib/lv2 "/usr/local/lib/$MA/lv2" "$REAL_HOME/.lv2" /zynthian/zynthian-plugins/lv2)
fi

declare -A SEEN=()          # realpath of a bundle -> 1
declare -A NEWEST=()        # bundle -> newest file time (epoch seconds)
declare -A URI_BUNDLES=()   # plugin URI -> bundles that contain it (one per line)
BUNDLES=()
ALLB=()                     # every bundle found, also those without a binary (needed to see who depends on whom)

command -v python3 >/dev/null || { say "python3 is needed to read the plugin definitions."; exit 1; }
say "Step 1/4: looking for LV2 bundles in:"
declare -A DIRSEEN=()
UNIQ=()
for d in "${DIRS[@]}"; do
    [ -n "$d" ] && [ -d "$d" ] || continue
    rd="$(realpath "$d")"
    case "$rd" in */presets|*/presets/*|*/lv2-presets*|*/lv2-widgets*)   # e.g. ~/.lv2 is a link to a presets folder on the Zynthian
        continue ;; esac
    [ -n "${DIRSEEN[$rd]:-}" ] && continue
    DIRSEEN[$rd]=1; UNIQ+=("$rd"); say "   $rd"
done
DIRS=("${UNIQ[@]}")

for d in "${DIRS[@]}"; do
    [ -n "$d" ] && [ -d "$d" ] || continue
    for b in "$d"/*.lv2; do
        [ -d "$b" ] || continue
        rb="$(realpath "$b")"
        [ -n "${SEEN[$rb]:-}" ] && continue
        ALLB+=("$rb")
        # a plugin bundle has its own binary: a real .so file. Bundles without one (presets, data, or
        # "complement" bundles that only add a modgui and link to the .so of another bundle) are not plugins.
        [ -n "$(find "$rb" -type f -name '*.so' -print -quit 2>/dev/null)" ] || continue
        SEEN[$rb]=1
        BUNDLES+=("$rb")
    done
done

total=${#BUNDLES[@]}
say "   found $total plugin bundles"
if [ "$total" -eq 0 ]; then
    say "No LV2 bundles found."
    exit 0
fi

# ---------------------------------------------------------------------------------------------------------------
# plugin_uris BUNDLE : prints "URI<TAB>NAME" for every plugin DEFINED in the bundle (a statement
# "<uri> a lv2:...Plugin" with its doap:name). Two bundles are only doubles when URI *and* name are the same.
# Only the type list of the statement counts, and presets (presets.ttl, pset:Preset) are ignored: a preset
# name or label that contains the word "Plugin" must never make two different plugins look like doubles.
plugin_uris() {
    python3 - "$1" <<'PY'
import os, re, sys
bundle = sys.argv[1]
stmt = re.compile(r'(<[^>\s]+>)\s+(?:a|rdf:type)\s+((?:[^;.<]|<[^>]*>)*)')
namere = [re.compile(r'doap:name\s+"((?:[^"\\]|\\.)*)"'), re.compile(r'lv2:name\s+"((?:[^"\\]|\\.)*)"'),
          re.compile(r'rdfs:label\s+"((?:[^"\\]|\\.)*)"')]

def block(text, start):
    """text of the Turtle statement that begins at start (up to the closing full stop)"""
    i, n, instr, iri = start, len(text), False, False
    while i < n:
        c = text[i]
        if instr:
            if c == '\\': i += 1
            elif c == '"': instr = False
        elif iri:
            if c == '>': iri = False
        elif c == '"': instr = True
        elif c == '<': iri = True
        elif c == '.' and (i + 1 >= n or text[i + 1] in ' \t\r\n'):
            return text[start:i]
        i += 1
    return text[start:]

def scan(path, names):
    try:
        text = open(path, errors='replace').read()
    except OSError:
        return set()
    found = set()
    for m in stmt.finditer(text):
        types = m.group(2)
        if re.search(r'Plugin\b', types) and 'Preset' not in types:
            uri = m.group(1)[1:-1]
            found.add(uri)
            blk = block(text, m.start())
            for rx in namere:
                nm = rx.search(blk)
                if nm:
                    names.setdefault(uri, nm.group(1).strip())
                    break
    return found

names = {}
files = [f for f in sorted(os.listdir(bundle)) if f.endswith('.ttl') and f not in ('manifest.ttl', 'presets.ttl')]
uris = scan(os.path.join(bundle, 'manifest.ttl'), names)
others = set()
for f in files:
    others |= scan(os.path.join(bundle, f), names)
if not uris:
    uris = others
for u in sorted(uris):
    print(u + "\t" + names.get(u, "").lower())
PY
}

# ---------------------------------------------------------------------------------------------------------------
# lilv (lv2ls / lv2info) reads the plugin definitions when it is installed: it is the same code that the hosts use.
# Every bundle is looked at on its own (a temporary folder with a link to it as the only LV2_PATH entry).
HAVE_LILV=0
command -v lv2ls > /dev/null 2>&1 && command -v lv2info > /dev/null 2>&1 && HAVE_LILV=1
# Own, always-initialised variables (never the environment's TMP / TMPDIR names), removed only after a check.
LILV_TMP=""
BK_TMP=""
safe_rm_tmp() {   # only ever removes a folder that this script created itself
    case "$1" in
        /*/.lv2dedupe.*|/*/.OLD_PLUGINS.*) [ -d "$1" ] && rm -rf -- "$1" ;;
    esac
}
cleanup() { safe_rm_tmp "$LILV_TMP"; safe_rm_tmp "$BK_TMP"; }
trap cleanup EXIT
LILV_TMP="$(mktemp -d "${TMPDIR:-/tmp}/.lv2dedupe.XXXXXX")" || { say "Cannot create a temporary folder."; exit 1; }

lilv_isolate() {   # lilv_isolate BUNDLE : LILV_TMP contains just a link to the bundle
    [ -n "$LILV_TMP" ] && [ -d "$LILV_TMP" ] || return 1
    find "$LILV_TMP" -mindepth 1 -maxdepth 1 -type l -delete
    ln -s "$1" "$LILV_TMP/$(basename "$1")"
}
lilv_uris() {      # lilv_uris BUNDLE : the plugin URIs lilv finds in this bundle
    lilv_isolate "$1"
    LV2_PATH="$LILV_TMP" lv2ls 2> /dev/null
}
lilv_field() {     # lilv_field BUNDLE URI FIELD : first value of "Name:" / "Binary:" / "Bundle:" in lv2info
    lilv_isolate "$1"
    LV2_PATH="$LILV_TMP" lv2info "$2" 2> /dev/null | awk -v f="$3:" '$1 == f { sub(/^[^:]*:[ \t]*/, ""); print; exit }'
}

# 2. Read the age of every bundle and find the plugins that are installed twice
i=0
for b in "${BUNDLES[@]}"; do
    i=$((i + 1))
    bar "$i" "$total" "Step 2/4: reading $(basename "$b")"
    newest="$(find "$b" -type f -printf '%T@\n' 2>/dev/null | cut -d. -f1 | sort -n | tail -1)"
    NEWEST[$b]="${newest:-0}"
    [ "$HAVE_LILV" -eq 1 ] && continue
    uris="$(plugin_uris "$b")"
    [ -z "$uris" ] && uris="bundle-name:$(basename "$b")"
    while IFS= read -r u; do
        [ -z "$u" ] && continue
        if [ -z "${URI_BUNDLES[$u]:-}" ]; then URI_BUNDLES[$u]="$b"; else URI_BUNDLES[$u]+=$'\n'"$b"; fi
    done <<< "$uris"
done

has_so() { [ -n "$(find "$1" -type f -name '*.so' -print -quit 2>/dev/null)" ]; }
has_modgui() { [ -d "$1/modgui" ] || grep -qs 'modgui:' "$1"/*.ttl 2>/dev/null; }
declare -A MODUI=()     # bundles that are a MOD-UI version: NEVER removed

COMPL=()      # "original<TAB>complement" pairs that are kept
if [ "$HAVE_LILV" -eq 1 ]; then
    # lilv itself reports every plugin URI that it finds in two bundles ("Replacing version..." / "Ignoring bundle...").
    # One lv2ls run over all plugin folders gives these pairs: URI, bundle that loses, bundle that wins.
    EXIST=(); for d in "${DIRS[@]}"; do [ -d "$d" ] && EXIST+=("$d"); done
    LPATH="$(IFS=:; echo "${EXIST[*]}")"
    PAIRS="$(LV2_PATH="$LPATH" lv2ls 2>&1 >/dev/null | awk '
        function clean(x) { sub(/^file:\/\//, "", x); sub(/\/$/, "", x); return x }
        /Replacing version/ { u=$0; sub(/.*Replacing version [^ ]* of </, "", u); sub(/> from <.*/, "", u)
                              a=$0; sub(/.* from </, "", a); sub(/>.*/, "", a); want=1; next }
        /Ignoring bundle/   { a=$0; sub(/.*Ignoring bundle </, "", a); sub(/>.*/, "", a); u=""; want=2; next }
        /found in </ && want==1 { b=$0; sub(/.* found in </, "", b); sub(/>.*/, "", b); print u "\t" clean(a) "\t" clean(b); want=0; next }
        /Newer version of </ && want==2 { u=$0; sub(/.*Newer version of </, "", u); sub(/> loaded from <.*/, "", u)
                              b=$0; sub(/.* loaded from </, "", b); sub(/>.*/, "", b); print u "\t" clean(a) "\t" clean(b); want=0; next }
    ')"
    npairs=0; [ -n "$PAIRS" ] && npairs="$(printf '%s\n' "$PAIRS" | wc -l)"
    say "Step 2/4: lilv reports $npairs plugin URIs loaded from two bundles."
    declare -A CSEEN=()
    while IFS=$'\t' read -r u a b; do
        [ -z "$u" ] && continue
        # MOD-UI version: named omx-complement-*, or the only one of the two that has a modgui
        for x in "$a" "$b"; do case "$(basename "$x")" in omx-complement-*) MODUI[$x]=1 ;; esac; done
        if has_modgui "$a" && ! has_modgui "$b"; then MODUI[$a]=1; fi
        if has_modgui "$b" && ! has_modgui "$a"; then MODUI[$b]=1; fi
        if [ -n "${MODUI[$a]:-}" ] || [ -n "${MODUI[$b]:-}" ]; then
            [ -z "${CSEEN[$a|$b]:-}" ] && { CSEEN[$a|$b]=1; COMPL+=("$a"$'\t'"$b"); }
        elif has_so "$a" && has_so "$b"; then
            # two bundles that each have their own binary: a real double
            for x in "$a" "$b"; do
                case $'\n'"${URI_BUNDLES[$u]:-}"$'\n' in *$'\n'"$x"$'\n'*) ;; *)
                    if [ -z "${URI_BUNDLES[$u]:-}" ]; then URI_BUNDLES[$u]="$x"; else URI_BUNDLES[$u]+=$'\n'"$x"; fi ;; esac
            done
        elif [ -z "${CSEEN[$a|$b]:-}" ]; then
            CSEEN[$a|$b]=1; COMPL+=("$a"$'\t'"$b")
        fi
    done <<< "$PAIRS"
    if [ "${#COMPL[@]}" -gt 0 ]; then
        say "Step 2/4: ${#COMPL[@]} complement bundles found. They are the MOD-UI version of a plugin, so BOTH are kept:"
        for pr in "${COMPL[@]}"; do
            IFS=$'\t' read -r a b <<< "$pr"
            printf '   %s  +  %s\n' "$(basename "$a")" "$(basename "$b")"
        done | sort
    fi
fi
say "Step 2/4: read $total bundles."

# ---------------------------------------------------------------------------------------------------------------
# 3. Duplicates: decide what to remove
declare -A REMOVE=()        # bundle -> reason
declare -A ASKED=()         # "a|b" -> 1
CONFLICT_FILES=()

human() { date -d "@$1" '+%Y-%m-%d %H:%M:%S'; }

# conflict_check CANDIDATE KEEPER : true when a file of CANDIDATE is the same time as, or newer than, the keeper's
conflict_check() {
    local cand=$1 keep=$2 rel t kt
    CONFLICT_FILES=()
    while IFS=$'\t' read -r rel t; do
        t="${t%.*}"
        if [ -e "$keep/$rel" ]; then kt="$(stat -c %Y "$keep/$rel")"; else kt="${NEWEST[$keep]}"; fi
        [ "$t" -ge "$kt" ] && CONFLICT_FILES+=("$rel")
    done < <(find "$cand" -type f -printf '%P\t%T@\n')
    [ "${#CONFLICT_FILES[@]}" -gt 0 ]
}

# bin_info BUNDLE : "YYYY-MM-DD HH:MM:SS  name.so" of the plugin executable (the newest *.so in the bundle)
bin_info() {
    local line
    line="$(find "$1" -type f -name '*.so' -printf '%T@\t%TY-%Tm-%Td %TH:%TM:%TS\t%P\n' 2>/dev/null | sort -n | tail -1)"
    if [ -z "$line" ]; then printf '%-19s  %s' "(no .so found)" ""; return; fi
    IFS=$'\t' read -r _ t name <<< "$line"
    printf '%s  %s' "${t:0:19}" "$name"
}

# newest_files BUNDLE INDENT : the two newest files, "YYYY-MM-DD HH:MM:SS  path", newest first
newest_files() {
    find "$1" -type f -printf '%T@\t%TY-%Tm-%Td %TH:%TM:%TS\t%P\n' 2>/dev/null | sort -t$'\t' -k1,1nr -k3,3 | head -2 \
        | awk -F'\t' -v ind="$2" '{ printf "%s%s  %s\n", ind, substr($2,1,19), $3 }'
}

# newest_one BUNDLE : "YYYY-MM-DD HH:MM:SS  path" of the newest file
newest_one() {
    newest_files "$1" "" | head -1
}

# Every listing uses the same fixed-width columns, so dates and times line up exactly (also between two listings):
#   YYYY-MM-DD HH:MM:SS  <size, 12 wide>  <path inside the bundle>
list_dir() {
    echo "   --- $1"
    find "$1" -type f -printf '%TY-%Tm-%Td %TH:%TM:%TS\t%s\t%P\n' | LC_ALL=C sort -t$'\t' -k3 \
        | awk -F'\t' '{ printf "   %s  %12d  %s\n", substr($1,1,19), $2, $3 }'
}

# compare_table KEEPER CANDIDATE : one row per file, the two dates side by side
compare_table() {
    local keep=$1 cand=$2 rel w=4 t
    declare -A K=() R=()
    declare -A ALL=()
    while IFS=$'\t' read -r t rel; do K[$rel]="${t:0:19}"; ALL[$rel]=1; done \
        < <(find "$keep" -type f -printf '%TY-%Tm-%Td %TH:%TM:%TS\t%P\n')
    while IFS=$'\t' read -r t rel; do R[$rel]="${t:0:19}"; ALL[$rel]=1; done \
        < <(find "$cand" -type f -printf '%TY-%Tm-%Td %TH:%TM:%TS\t%P\n')
    for rel in "${!ALL[@]}"; do [ "${#rel}" -gt "$w" ] && w=${#rel}; done
    printf '   %-*s  %-19s  %-19s\n' "$w" "file" "KEPT" "TO BE REMOVED"
    printf '   %-*s  %-19s  %-19s\n' "$w" "$(printf '%*s' "$w" '' | tr ' ' '-')" "-------------------" "-------------------"
    while IFS= read -r rel; do
        local k="${K[$rel]:--}" r="${R[$rel]:--}" mark=""
        [ "$r" != "-" ] && [ "$k" != "-" ] && [[ ! "$r" < "$k" ]] && mark="  <== same time or newer"
        printf '   %-*s  %-19s  %-19s%s\n' "$w" "$rel" "$k" "$r" "$mark"
    done < <(printf '%s\n' "${!ALL[@]}" | LC_ALL=C sort)
}

ask() {  # ask KEEPER CANDIDATE ; sets ANSWER: cand | keep | none
    local keep=$1 cand=$2 a
    say ""
    say "=================================================================================================="
    say "CONFLICT: a file in the directory to be removed is the same date/time as, or newer than, the one kept."
    say "   Files concerned (first 5 of ${#CONFLICT_FILES[@]}): ${CONFLICT_FILES[*]:0:5}"
    say ""
    say "${GREEN}EXECUTABLE (plugin binary):${RESET}"
    cline "$GREEN" "$(printf '   %-14s  ' 'KEPT')" "$(bin_info "$keep")"
    cline "$GREEN" "$(printf '   %-14s  ' 'TO BE REMOVED')" "$(bin_info "$cand")"
    say ""
    say "${ORANGE}NEWEST FILE:${RESET}"
    cline "$ORANGE" "$(printf '   %-14s  ' 'KEPT')" "$(newest_one "$keep")"
    cline "$ORANGE" "$(printf '   %-14s  ' 'TO BE REMOVED')" "$(newest_one "$cand")"
    say ""
    say "SIDE BY SIDE (dates aligned):"
    compare_table "$keep" "$cand"
    say ""
    say "KEPT (newest by file dates):"
    list_dir "$keep"
    say ""
    say "WOULD BE REMOVED (oldest):"
    list_dir "$cand"
    say ""
    ANSWER=none
    [ "$DRY" -eq 1 ] && { say "(dry run: no question asked, treated as no action)"; return; }
    while true; do
        printf '   [1] remove %s\n   [2] remove %s\n   [n] no action (default)\n   Choice: ' "$cand" "$keep"
        if ! read -r a < "$PROMPT_IN" 2>/dev/null; then echo; ANSWER=none; return; fi
        case "${a:-n}" in
            1) ANSWER=cand; return ;;
            2) ANSWER=keep; return ;;
            n|N|"") ANSWER=none; return ;;
            *) echo "   Please answer 1, 2 or n." ;;
        esac
    done
}

# A bundle whose files another bundle refers to (a complement bundle uses its binary) is never removed.
used_by_other() {   # used_by_other BUNDLE : sets USED_BY
    local o
    for o in "${ALLB[@]}"; do
        [ "$o" = "$1" ] && continue
        if grep -qF -- "$1/" "$o"/*.ttl 2> /dev/null; then USED_BY="$o"; return 0; fi
    done
    return 1
}
try_remove() {      # try_remove BUNDLE REASON
    case "$(basename "$1")" in omx-complement-*) MODUI[$1]=1 ;; esac
    if [ -n "${MODUI[$1]:-}" ]; then
        say "   -> NOT removed, it is the MOD-UI version: $1"
        return 1
    fi
    if used_by_other "$1"; then
        say "   -> NOT removed, it is used by $USED_BY: $1"
        return 1
    fi
    REMOVE[$1]="$2"
}

say "Step 3/4: checking for double plugins..."
found=0
while IFS= read -r uri; do
    [ -z "$uri" ] && continue
    mapfile -t members <<< "${URI_BUNDLES[$uri]}"
    live=()
    for m in "${members[@]}"; do [ -z "${REMOVE[$m]:-}" ] && live+=("$m"); done
    [ "${#live[@]}" -lt 2 ] && continue

    # newest first
    mapfile -t sorted < <(for m in "${live[@]}"; do printf '%s\t%s\n' "${NEWEST[$m]}" "$m"; done | sort -t$'\t' -k1,1nr -k2,2 | cut -f2)
    keeper="${sorted[0]}"
    say ""
    say "Double plugin: ${uri//$'\t'/   name: }"
    w=0; for m in "${sorted[@]}"; do [ "${#m}" -gt "$w" ] && w=${#m}; done
    say "${GREEN}   Executable (plugin binary):${RESET}"
    for m in "${sorted[@]}"; do cline "$GREEN" "$(printf '      %-*s  ' "$w" "$m")" "$(bin_info "$m")"; done
    say "${ORANGE}   Newest file:${RESET}"
    for m in "${sorted[@]}"; do cline "$ORANGE" "$(printf '      %-*s  ' "$w" "$m")" "$(newest_one "$m")"; done
    found=1

    for cand in "${sorted[@]:1}"; do
        [ -n "${REMOVE[$cand]:-}" ] && continue
        [ -n "${ASKED[$keeper|$cand]:-}" ] && continue
        ASKED[$keeper|$cand]=1
        if conflict_check "$cand" "$keeper"; then
            ask "$keeper" "$cand"
            case "$ANSWER" in
                cand) try_remove "$cand" "chosen (conflict)" ;;
                keep) try_remove "$keeper" "chosen (conflict)"; keeper="$cand" ;;
                *)    say "   -> no action for $cand" ;;
            esac
        else
            try_remove "$cand" "older double" && say "   -> oldest, to be removed: $cand"
        fi
    done
done < <(printf '%s\n' "${!URI_BUNDLES[@]}" | sort)

[ "$found" -eq 0 ] && { say "No double plugins found. Nothing to do."; exit 0; }
if [ "${#REMOVE[@]}" -eq 0 ]; then say ""; say "Nothing selected for removal."; exit 0; fi

say ""
say "To be removed (${#REMOVE[@]}):"
for b in "${!REMOVE[@]}"; do say "$(printf '   %s   binary: %s' "$b" "$(bin_info "$b")")"; done | sort

if [ "$DRY" -eq 1 ]; then
    say ""
    say "Dry run: nothing was backed up or removed."
    exit 0
fi

# ---------------------------------------------------------------------------------------------------------------
# 4. One backup archive, then remove
say ""
say "Step 4/4: backup to $BACKUP and removal"
BK_TMP="$(mktemp -d "$(dirname "$BACKUP")/.OLD_PLUGINS.XXXXXX")" || { say "Cannot create a temporary folder next to $BACKUP"; exit 1; }

if [ -f "$BACKUP" ]; then
    say "   $BACKUP exists: new plugins are added to it."
    gzip -dc "$BACKUP" > "$BK_TMP/old.tar" || { say "Cannot read the existing backup. Nothing removed."; exit 1; }
else
    tar -cf "$BK_TMP/old.tar" -T /dev/null
fi

list=("${!REMOVE[@]}")
n=0; tot=${#list[@]}
for b in "${list[@]}"; do
    n=$((n + 1))
    bar "$n" "$tot" "backing up $(basename "$b")"
    tar -rf "$BK_TMP/old.tar" -C / "${b#/}" || { say "Backup failed for $b. Nothing removed."; exit 1; }
done
say "   compressing..."
gzip -c "$BK_TMP/old.tar" > "$BK_TMP/new.tar.gz" || { say "Compression failed. Nothing removed."; exit 1; }

say "   verifying the archive..."
for b in "${list[@]}"; do
    tar -tzf "$BK_TMP/new.tar.gz" "${b#/}/" > /dev/null 2>&1 || tar -tzf "$BK_TMP/new.tar.gz" 2>/dev/null | grep -q "^${b#/}/" \
        || { say "Backup check failed for $b. Nothing removed."; exit 1; }
done
mv -f "$BK_TMP/new.tar.gz" "$BACKUP" || { say "Cannot write $BACKUP. Nothing removed."; exit 1; }
say "   backup ready: $BACKUP ($(du -h "$BACKUP" | cut -f1))"

n=0
for b in "${list[@]}"; do
    n=$((n + 1))
    bar "$n" "$tot" "removing $(basename "$b")"
    case "$b" in */*.lv2) [ -d "$b" ] && rm -rf -- "$b" ;; *) say "Refusing to remove $b (not a .lv2 folder)" ;; esac
done
say "Done: removed ${#list[@]} bundle(s). They are in $BACKUP."
say "Restore with:  sudo tar -xzf $BACKUP -C /"
say "Restart the host afterwards (pi-Stomp: sudo systemctl restart mod-ui, Zynthian: systemctl restart zynthian)."
