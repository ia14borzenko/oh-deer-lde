#!/usr/bin/env bash
# Определение Linux и подсказки для системных пакетов. Работает до установки Python.
# Аргумент — корень файловой системы (для проверки образов и тестов).
lde_detect_distro() {
  local root="${1:-/}" file key value name="" like="" candidate
  local -a parents=()
  LDE_OS_ID=unknown
  LDE_OS_VERSION=""
  LDE_OS_NAME=""
  LDE_OS_FAMILY=""
  LDE_PKG_MANAGER=""
  file="${root%/}/etc/os-release"
  if [[ ! -f "$file" || ! -r "$file" ]]; then file="${root%/}/usr/lib/os-release"; fi
  if [[ -f "$file" && -r "$file" ]]; then
    # Читаем поля как данные. Не запускаем код из os-release.
    while IFS='=' read -r key value || [[ -n "$key" ]]; do
      value=${value%$'\r'}
      case "$value" in
        \"*\") value=${value:1:-1} ;;
        \'*\') value=${value:1:-1} ;;
      esac
      case "$key" in
        ID)          LDE_OS_ID=${value:-unknown} ;;
        ID_LIKE)     like=$value ;;
        PRETTY_NAME) LDE_OS_NAME=$value ;;
        NAME)        name=$value ;;
        VERSION_ID)  LDE_OS_VERSION=$value ;;
      esac
    done < "$file"
  fi
  LDE_OS_NAME=${LDE_OS_NAME:-${name:-$LDE_OS_ID}${LDE_OS_VERSION:+ $LDE_OS_VERSION}}
  read -r -a parents <<< "$like"
  # Сначала сам дистрибутив, затем его предки в порядке ID_LIKE.
  for candidate in "$LDE_OS_ID" "${parents[@]}"; do
    case "$candidate" in
      arch|endeavouros|manjaro) LDE_OS_FAMILY=arch; LDE_PKG_MANAGER=pacman ;;
      ubuntu) LDE_OS_FAMILY=ubuntu; LDE_PKG_MANAGER=apt ;;
      debian) LDE_OS_FAMILY=debian; LDE_PKG_MANAGER=apt ;;
      fedora|rhel|centos|rocky|almalinux) LDE_OS_FAMILY=fedora; LDE_PKG_MANAGER=dnf ;;
      *) continue ;;
    esac
    break
  done
}

lde_print_distro() {
  printf 'Система: %s (ID=%s, %s)\n' "$LDE_OS_NAME" "$LDE_OS_ID" "$(uname -m)"
  printf 'Пакетный менеджер: %s\n' "${LDE_PKG_MANAGER:-не определён}"
}

# На входе имена компонентов LDE. Команду только показываем, sudo не запускаем.
lde_package_hint() {
  local label=$1 component pkg command
  shift
  (( $# )) || return 0
  case "$LDE_PKG_MANAGER" in
    pacman) command='sudo pacman -S --needed' ;;
    apt)    command='sudo apt install' ;;
    dnf)    command='sudo dnf install' ;;
    *) printf '%s — установите вручную: %s\n' "$label" "$*"; return 0 ;;
  esac
  local -a packages=()
  local -A seen=()
  for component in "$@"; do
    case "$LDE_PKG_MANAGER:$component" in
      pacman:python3|pacman:venv) pkg=python ;;
      apt:venv) pkg=python3-venv ;;
      dnf:venv) pkg=python3 ;;
      apt:xz) pkg=xz-utils ;;
      pacman:numpy|pacman:matplotlib) pkg=python-$component ;;
      apt:numpy|apt:matplotlib|dnf:numpy|dnf:matplotlib) pkg=python3-$component ;;
      pacman:libreoffice) pkg=libreoffice-fresh ;;
      apt:libreoffice|dnf:libreoffice) pkg=libreoffice-writer ;;
      apt:poppler|dnf:poppler) pkg=poppler-utils ;;
      dnf:imagemagick) pkg=ImageMagick ;;
      apt:chromium)
        if [[ "$LDE_OS_FAMILY" == ubuntu ]]; then pkg=chromium-browser; else pkg=chromium; fi ;;
      *) pkg=$component ;;
    esac
    if [[ -z "${seen[$pkg]:-}" ]]; then packages+=("$pkg"); seen[$pkg]=1; fi
  done
  printf '%s: %s %s\n' "$label" "$command" "${packages[*]}"
}

lde_prerequisites() {
  local tool
  local -a missing=()
  for tool in git curl tar gzip xz perl; do
    if ! have "$tool"; then missing+=("$tool"); fi
  done
  if ! have python3; then
    missing+=(python3 venv)
  elif ! python3 -c 'import sys; sys.exit(sys.version_info < (3, 11))' 2>/dev/null; then
    lde_warn "Для LDE нужен Python 3.11 или новее. Проверьте python3 --version."
  elif ! python3 -c 'import venv, ensurepip' 2>/dev/null; then
    missing+=(venv)
  fi
  lde_package_hint "Для установки LDE" "${missing[@]}"
}
