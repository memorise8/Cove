#!/usr/bin/env bash
set -euo pipefail

SMB_CONF="/etc/samba/smb.conf"
NAS_INCLUDE="/etc/samba/family-nas.conf"

usage() {
    cat <<'EOF'
usage:
  family-nas-samba-admin install-config <force_user> <users_root>
  family-nas-samba-admin enable-user <samba_username> <home_path> <comment> <password> <force_user>
  family-nas-samba-admin disable-user <samba_username>
  family-nas-samba-admin set-password <samba_username> <password>
EOF
}

require_username() {
    local value="$1"
    if [[ ! "$value" =~ ^[a-z_][a-z0-9_-]{0,30}$ ]]; then
        echo "invalid samba username: $value" >&2
        exit 2
    fi
}

require_force_user() {
    local value="$1"
    if [[ ! "$value" =~ ^[a-z_][a-z0-9_-]{0,30}$ ]]; then
        echo "invalid force user: $value" >&2
        exit 2
    fi
}

require_home_path() {
    local value="$1"
    if [[ "$value" != /nas/users/* ]] || [[ "$value" == *".."* ]]; then
        echo "invalid home path: $value" >&2
        exit 2
    fi
}

ensure_include() {
    cp -n "$SMB_CONF" "${SMB_CONF}.family-nas.bak" >/dev/null 2>&1 || true
    python3 - "$SMB_CONF" "$NAS_INCLUDE" <<'PY'
from pathlib import Path
import sys

conf_path = Path(sys.argv[1])
include_line = f"include = {sys.argv[2]}"
lines = conf_path.read_text().splitlines()
filtered = [
    line
    for line in lines
    if line.strip() not in {include_line, f";{include_line}"}
]

insert_at = None
for index, line in enumerate(filtered):
    if "Share Definitions" in line:
        insert_at = index
        break

if insert_at is None:
    filtered.append(include_line)
else:
    filtered.insert(insert_at, include_line)

conf_path.write_text("\n".join(filtered) + "\n")
PY
}

disable_legacy_shared_folder() {
    if ! grep -q '^\[SharedFolder\][[:space:]]*$' "$SMB_CONF"; then
        return
    fi

    local tmp
    tmp="$(mktemp)"
    awk '
        BEGIN { skip = 0 }
        /^\[SharedFolder\][[:space:]]*$/ {
            print "; disabled by Family NAS Samba integration"
            print ";" $0
            skip = 1
            next
        }
        skip && /^\[/ {
            skip = 0
        }
        skip {
            print ";" $0
            next
        }
        { print }
    ' "$SMB_CONF" > "$tmp"
    mv "$tmp" "$SMB_CONF"
}

write_include_config() {
    local force_user="$1"
    local users_root="$2"

    require_force_user "$force_user"
    require_home_path "$users_root/example"

    cat > "$NAS_INCLUDE" <<EOF
[homes]
   comment = Family NAS Home Directories
   browseable = no
   read only = no
   valid users = %S
   force user = $force_user
   create mask = 0664
   directory mask = 0775
   veto files = /.DS_Store/Thumbs.db/
EOF
}

reload_samba() {
    testparm -s >/dev/null
    systemctl reload smbd
}

enable_user() {
    local samba_username="$1"
    local home_path="$2"
    local comment="$3"
    local password="$4"
    local force_user="$5"

    require_username "$samba_username"
    require_home_path "$home_path"
    require_force_user "$force_user"

    if ! id -u "$samba_username" >/dev/null 2>&1; then
        useradd --system --no-create-home --home-dir "$home_path" --shell /usr/sbin/nologin --comment "$comment" "$samba_username"
    else
        usermod --home "$home_path" --comment "$comment" "$samba_username"
    fi

    mkdir -p "$home_path"
    chown "$force_user:$force_user" "$home_path"

    if pdbedit -L -u "$samba_username" >/dev/null 2>&1; then
        printf '%s\n%s\n' "$password" "$password" | smbpasswd -s "$samba_username" >/dev/null
    else
        printf '%s\n%s\n' "$password" "$password" | smbpasswd -a -s "$samba_username" >/dev/null
    fi
    smbpasswd -e "$samba_username" >/dev/null || true
}

disable_user() {
    local samba_username="$1"
    require_username "$samba_username"
    if id -u "$samba_username" >/dev/null 2>&1; then
        smbpasswd -d "$samba_username" >/dev/null || true
    fi
}

set_password() {
    local samba_username="$1"
    local password="$2"
    require_username "$samba_username"
    if ! id -u "$samba_username" >/dev/null 2>&1; then
        echo "missing samba system user: $samba_username" >&2
        exit 3
    fi
    printf '%s\n%s\n' "$password" "$password" | smbpasswd -s "$samba_username" >/dev/null
    smbpasswd -e "$samba_username" >/dev/null || true
}

main() {
    local command="${1:-}"
    case "$command" in
        install-config)
            if [[ $# -ne 3 ]]; then
                usage >&2
                exit 2
            fi
            write_include_config "$2" "$3"
            disable_legacy_shared_folder
            ensure_include
            reload_samba
            ;;
        enable-user)
            if [[ $# -ne 6 ]]; then
                usage >&2
                exit 2
            fi
            enable_user "$2" "$3" "$4" "$5" "$6"
            ;;
        disable-user)
            if [[ $# -ne 2 ]]; then
                usage >&2
                exit 2
            fi
            disable_user "$2"
            ;;
        set-password)
            if [[ $# -ne 3 ]]; then
                usage >&2
                exit 2
            fi
            set_password "$2" "$3"
            ;;
        *)
            usage >&2
            exit 2
            ;;
    esac
}

main "$@"
