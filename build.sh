#!/bin/bash
# Offline by default. Only explicit queue actions can change the system.
set -euo pipefail
repo="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
src="$repo/third_party/brlaser"
rev=edf2770c4573973d5b90ce57ec407e675348c196
queue=LJ2405D_ARM_Test
original=Lenovo_LJ2405D
dest="/Library/Printers/$queue"
filter="$dest/rastertobrlaser"
ppd="/etc/cups/ppd/$queue.ppd"
usb_pattern='^usb://Lenovo/LJ2405D([?][^[:space:]]+)?$'
system_path=/usr/bin:/bin:/usr/sbin:/sbin

fail() {
    echo "$*" >&2
    exit 1
}

build_filters() (
    local out=$1 mode=$2
    if [[ ! -f "$src/CMakeLists.txt" ]]; then
        echo 'Initialize brlaser first: git submodule update --init third_party/brlaser' >&2
        exit 1
    fi
    if [[ "$(git -C "$src" rev-parse HEAD)" != "$rev" ]]; then
        echo "Expected brlaser $rev. Check the submodule revision before patching." >&2
        exit 1
    fi
    if [[ -e "$out" && ! -f "$out/.lj2405d-build" ]]; then
        echo "Choose a new directory or a previous LJ2405D build directory: $out" >&2
        exit 1
    fi

    # Build from the pinned tree so uncommitted submodule edits stay untouched.
    work="$(mktemp -d "${TMPDIR:-/tmp}/lj2405d-build.XXXXXXXX")"
    trap 'rm -rf -- "$work"' EXIT
    git -C "$src" archive "$rev" | tar -xf - -C "$work"
    (
        cd "$work"
        cmake -S . -B build -DCMAKE_OSX_ARCHITECTURES=arm64
        cmake --build build -j4
        ctest --test-dir build --output-on-failure

        mkdir stock trial
        cp build/rastertobrlaser stock/
        cp build/ppd/brl2300d.ppd stock/
        if [[ $mode == stock ]]; then
            cupstestppd -I filters stock/brl2300d.ppd
            exit 0
        fi
        cmake --build build --target brdecode
        patch -F 0 -p1 < "$repo/research/lj2405d-600dpi.patch"
        clang++ -std=c++11 -arch arm64 -Ibuild src/main.cc src/job.cc src/line.cc src/debug.cc \
            -lcups -o trial/rastertobrlaser

        # The duplex command change and the back-side rotation must be paired.
        grep -Fqx '*cupsBackSide: "Rotated"' stock/brl2300d.ppd
        grep -Fqx '*ImageableArea A4/A4: "8 8 587 826"' stock/brl2300d.ppd
        sed -E -e '/^\*cupsBackSide: "Rotated"$/d' \
            -e '/^\*Resolution 600dpi/s|/HWResolution|/cupsInteger9 2405/HWResolution|' \
            -e '/^\*Resolution /{ / 600dpi\//!d; }' \
            -e '/^\*(PageSize|PageRegion|ImageableArea|PaperDimension) /{ / A4\//!d; }' \
            -e 's|^\*ImageableArea A4/A4: "8 8 587 826"$|*ImageableArea A4/A4: "12 12 583 830"|' \
            stock/brl2300d.ppd > trial/lj2405d.ppd
        grep -Fqx '*ImageableArea A4/A4: "12 12 583 830"' trial/lj2405d.ppd
        if grep -q '^\*cupsBackSide:' trial/lj2405d.ppd; then exit 1; fi
        cupstestppd -I filters stock/brl2300d.ppd trial/lj2405d.ppd
        for binary in build/brdecode stock/rastertobrlaser trial/rastertobrlaser; do
            lipo -verify_arch arm64 "$binary"
            file "$binary"
        done
    )

    mkdir -p "$out/stock"
    cp "$work/stock/"* "$out/stock/"
    if [[ $mode == both ]]; then
        mkdir -p "$out/trial"
        cp "$work/trial/"* "$out/trial/"
        cp "$work/build/brdecode" "$out/"
    fi
    printf '%s\n' "$rev" > "$out/.lj2405d-build"
)

verify_binary() {
    lipo -verify_arch arm64 "$1"
    codesign --verify --strict "$1"
}

stage_ppd() {
    local dir=$1 output=$2 source
    source="$dir/brl2300d.ppd"
    if [[ $variant == trial ]]; then source="$dir/lj2405d.ppd"; fi
    verify_binary "$dir/rastertobrlaser"
    awk -v variant="$variant" -v path="$filter" '
        /^\*cupsFilter/ { filters++ }
        /\/cupsInteger9 2405/ { trial = 1 }
        /^\*1284DeviceID:/ { next }
        /^\*(PageSize|PageRegion|ImageableArea|PaperDimension) / && !/ A4\// { next }
        /^\*Resolution / && !/ 600dpi\// { next }
        {
            replaced += gsub("/Library/Printers/brlaser/Filter/rastertobrlaser", path)
            gsub(/Brother HL-L2300D series/, "Lenovo LJ2405D ARM Test " variant)
            gsub(/"[(]HL-L2300D series[)]"/, "\"(LJ2405D)\"")
            gsub(/"Brother"/, "\"Lenovo\"")
            print
        }
        END { if (filters != 1 || replaced != 1 || (trial == 1) != (variant == "trial")) exit 1 }
    ' "$source" > "$output" || fail 'Unexpected PPD filter chain or variant.'
    cupstestppd -I filters "$output"
}

discover_usb() {
    local devices type uri extra found=''
    devices=$(lpinfo -v) || fail 'USB discovery failed.'
    while read -r type uri extra; do
        [[ $type == direct && $uri =~ $usb_pattern && -z $extra ]] || continue
        [[ -z $found ]] || fail 'Multiple USB LJ2405D devices found. Connect only one.'
        found=$uri
    done <<< "$devices"
    [[ -n $found ]] || fail 'No direct USB LJ2405D found. Check power, USB and lpinfo -v.'
    echo "$found"
}

queue_uri() {
    local line pattern='(^|[[:space:]:：])(usb://[^[:space:]]+)$' uri
    line=$(lpstat -v "$1") || fail "Could not read the device for $1."
    [[ $line =~ $pattern ]] || fail 'Missing USB printer URI.'
    uri=${BASH_REMATCH[2]}
    [[ $uri =~ $usb_pattern ]] || fail 'Unexpected printer URI.'
    echo "$uri"
}

require_idle() {
    local jobs
    jobs=$(lpstat -o "$1")
    [[ -z $jobs ]] || fail "$1 has unfinished jobs."
}

# Read the non-localized name, type, printer URI and device URI. Empty is valid.
refresh_queues() {
    local name type printer device
    queues=$(lpstat -l -e) || fail 'Could not list queues.'
    occupied=no
    if [[ -e $ppd || -L $ppd ]]; then occupied=yes; fi
    while read -r name type printer device; do
        [[ -n $name && $name != */* ]] || continue
        shopt -s nocasematch
        if [[ $name == "$queue" ]]; then occupied=yes; fi
        shopt -u nocasematch
        if [[ $1 == peers && $name != "$queue" && $device =~ $usb_pattern ]]; then
            require_idle "$name"
        fi
    done <<< "$queues"
}

default_is() {
    [[ $current == *" $1" || $current == *"：$1" || $current == *":$1" ]]
}

check_files() {
    local path info
    [[ -d $dest && -f $filter ]] || fail 'Missing installed filter.'
    for path in "$dest" "$filter"; do
        [[ ! -L $path ]] || fail 'Unexpected symlink.'
        info=$(stat -f '%u:%g:%OLp' "$path")
        [[ $info == 0:0:755 ]] || fail "Unexpected owner or permissions on $path."
    done
    verify_binary "$filter"
}

check_queue() {
    local actual
    actual=$(queue_uri "$queue")
    [[ -z $expected || $actual == "$expected" ]] || fail 'Queue USB devices differ.'
    [[ -f $ppd && ! -L $ppd ]] &&
        grep -Eq '^\*ModelName: "Lenovo LJ2405D ARM Test (stock|trial)"$' "$ppd" &&
        [[ $(grep -c '^\*cupsFilter' "$ppd") == 1 ]] &&
        grep -Fqx "*cupsFilter: \"application/vnd.cups-raster 33 $filter\"" "$ppd" ||
        fail 'Refusing to manage an unrelated queue.'
}

admin() {
    /usr/bin/osascript -e 'on run argv' -e \
        'do shell script (item 1 of argv) with administrator privileges' -e 'end run' "$1"
}

check_removable() (
    check_files
    shopt -s dotglob nullglob
    set -- "$dest"/*
    [[ $# == 1 && $1 == "$filter" ]] || fail 'Unexpected files in test directory.'
)

remove_files() {
    check_removable
    admin "/bin/rm $filter && /bin/rmdir $dest"
}

rollback_filter() {
    refresh_queues names
    if [[ $occupied == no ]]; then
        remove_files
    else
        echo 'Inspect the queue before using --remove to roll back.' >&2
    fi
}

install_queue() (
    local binary prepared previous='' mode=stock
    [[ $occupied == no && ! -e $dest && ! -L $dest ]] || fail 'Test name or directory already in use.'
    if [[ -z $expected ]]; then expected=$(discover_usb); fi
    if [[ -n $queues ]]; then previous=$(lpstat -d); fi
    # A fixed template keeps user-controlled paths out of the privileged command.
    # Bash 3.2 drops function locals before the subshell EXIT trap runs.
    rollback=no
    tmp=$(mktemp -d /private/tmp/lj2405d-install.XXXXXXXX)
    trap 'rm -rf -- "$tmp"; if [[ $rollback == yes ]]; then rollback_filter; fi' EXIT
    if [[ $variant == trial ]]; then mode=both; fi
    PATH="$build_path" build_filters "$tmp/build" "$mode"
    binary="$tmp/build/$variant/rastertobrlaser"
    prepared="$tmp/lj2405d.ppd"
    stage_ppd "$tmp/build/$variant" "$prepared"
    refresh_queues peers
    [[ $occupied == no ]] || fail 'Test queue name now in use.'
    admin "/bin/mkdir -m 755 $dest && /usr/bin/install -o root -g wheel -m 755 $binary $filter"
    rollback=yes
    check_files
    cmp -s "$binary" "$filter" || fail 'Installed filter differs.'
    cupstestppd "$prepared"
    refresh_queues peers
    [[ $occupied == no ]] || fail 'Test queue name now in use.'
    lpadmin -p "$queue" -D "$queue" -v "$expected" -P "$prepared" -o printer-is-shared=false -E
    check_queue
    cupstestppd "$ppd"
    if [[ -n $previous ]]; then
        current=$(lpstat -d)
        [[ $current == "$previous" ]] || fail 'Default changed. Check lpstat -d and restore the previous default.'
    fi
    rollback=no
    echo "Installed and verified $queue ($variant). No jobs sent."
)

remove_queue() {
    check_removable
    if [[ $occupied == yes ]]; then
        check_queue
        require_idle "$queue"
        lpadmin -x "$queue"
    else
        cmp -s "$filter" "$repo/build/stock/rastertobrlaser" ||
            cmp -s "$filter" "$repo/build/trial/rastertobrlaser" ||
            fail 'No queue and no matching local build. Leaving filter in place.'
    fi
    refresh_queues names
    [[ $occupied == no ]] || fail 'Queue still exists. Leaving filter in place.'
    remove_files
    echo 'Removed test installation.'
}

usage() {
    cat <<'HELP'
./build.sh [output-directory]       Build both filters offline (default: build/)
./build.sh --install                Build, test, install from USB and verify
./build.sh --check                  Verify the installed filter and queue
./build.sh --remove                 Remove the verified, idle test queue and filter
./build.sh --discover               Check for exactly one direct USB LJ2405D
./build.sh --stage                  Prepare a PPD from the existing offline build
./build.sh --restore-default        Restore Lenovo_LJ2405D only from the test default
Add --from-lenovo to --install, --check or --remove to require the original default queue.
For experiments only, add --trial to --stage or --install to select the patched filter.
HELP
}

main() {
    local action=${1:-} variant=stock from_lenovo=no expected='' current='' queues occupied
    local build_path=$PATH option
    case "$action" in
        --help|-h) usage; return ;;
        --install|--check|--remove|--discover|--stage|--restore-default) shift ;;
        -*) usage >&2; exit 1 ;;
        *)
            [[ $# -le 1 ]] || fail 'Expected one output directory. See --help.'
            build_filters "${action:-$repo/build}" both
            echo "Built stock and trial filters in ${action:-$repo/build}. Nothing installed or printed."
            return ;;
    esac
    for option in "$@"; do
        case "$action:$option" in
            --install:--trial|--stage:--trial) variant=trial ;;
            --install:--from-lenovo|--check:--from-lenovo|--remove:--from-lenovo) from_lenovo=yes ;;
            *) fail "Invalid option for $action. See --help." ;;
        esac
    done

    [[ $EUID != 0 ]] || fail 'Run as the desktop user without sudo.'
    PATH=$system_path
    case "$action" in
        --stage) stage_ppd "$repo/build/$variant" "$repo/build/$queue-$variant.ppd"; return ;;
        --discover)
            discover_usb >/dev/null
            echo 'Found one direct USB LJ2405D. Nothing installed or printed.'
            return ;;
        --restore-default) from_lenovo=yes ;;
    esac
    if [[ $from_lenovo == yes ]]; then
        expected=$(queue_uri "$original")
        current=$(lpstat -d)
        if [[ $action != --restore-default ]]; then
            default_is "$original" || fail 'Keep the original queue as default. See --restore-default.'
        fi
    fi
    case "$action" in
        --check|--restore-default)
            check_files
            check_queue
            cupstestppd "$ppd"
            if [[ $action == --restore-default ]] && ! default_is "$original"; then
                default_is "$queue" || fail 'Unrelated default. Leaving it alone.'
                lpoptions -d "$original" >/dev/null
                current=$(lpstat -d)
                default_is "$original" || fail 'Could not restore the original default.'
            fi
            echo 'Test filter and queue verified.' ;;
        --install|--remove)
            if [[ $from_lenovo == yes ]]; then require_idle "$original"; fi
            refresh_queues peers
            if [[ $action == --install ]]; then install_queue; else remove_queue; fi ;;
    esac
}

if [[ ${BASH_SOURCE[0]} == "$0" ]]; then
    main "$@"
fi
