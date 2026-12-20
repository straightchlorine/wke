#!/usr/bin/env bash
# Validates k8s/base with kustomize + kubeconform, installing pinned tool
# versions into ~/.local/bin when they are missing.
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
INSTALL_DIR="${HOME}/.local/bin"
mkdir -p "${INSTALL_DIR}"
export PATH="${INSTALL_DIR}:${PATH}"

KUSTOMIZE_VERSION="5.8.1"
KUSTOMIZE_URL="https://github.com/kubernetes-sigs/kustomize/releases/download/kustomize%2Fv${KUSTOMIZE_VERSION}/kustomize_v${KUSTOMIZE_VERSION}_linux_amd64.tar.gz"
KUSTOMIZE_SHA256="029a7f0f4e1932c52a0476cf02a0fd855c0bb85694b82c338fc648dcb53a819d"

KUBECONFORM_VERSION="0.8.0"
KUBECONFORM_URL="https://github.com/yannh/kubeconform/releases/download/v${KUBECONFORM_VERSION}/kubeconform-linux-amd64.tar.gz"
KUBECONFORM_SHA256="9bc2bffbf71f261128533edaf912153948b7ff238f9a531ae6d34466ec287883"

# Pinned to a commit sha (not main) so a catalog change cannot change the
# result without a script edit. Refresh with:
#   curl -s https://api.github.com/repos/datreeio/CRDs-catalog/commits/main \
#     | sed -n 's/.*"sha": "\([0-9a-f]\{40\}\)".*/\1/p' | head -1
CRDS_CATALOG_SHA="ad3b08c5045129d7bb1eeffd8e61719b2c8dd1e2"
CRD_SCHEMA_LOCATION="https://raw.githubusercontent.com/datreeio/CRDs-catalog/${CRDS_CATALOG_SHA}/{{.Group}}/{{.ResourceKind}}_{{.ResourceAPIVersion}}.json"
# Matches the cluster version (rke2 v1.35.4).
KUBERNETES_VERSION="${KUBERNETES_VERSION:-1.35.4}"

verify_sha256() {
  local file="$1" expected="$2"
  local actual
  actual="$(sha256sum "${file}" | cut -d' ' -f1)"
  if [ "${actual}" != "${expected}" ]; then
    echo "checksum mismatch for ${file}: expected ${expected}, got ${actual}" >&2
    exit 1
  fi
}

# Installs a pinned release tarball unless the right version is on PATH.
# version_cmd prints the binary's version, checked for "v${version}".
install_tool() {
  local name="$1" version="$2" version_cmd="$3" url="$4" sha256="$5"
  if command -v "${name}" >/dev/null 2>&1 \
    && ${version_cmd} 2>/dev/null | grep -q "v${version}"; then
    return
  fi

  if [ "$(uname -m)" != "x86_64" ]; then
    echo "${name} v${version} not on PATH; pinned checksums are linux/amd64 only (got $(uname -m))" >&2
    exit 1
  fi

  echo "installing ${name} v${version}"
  local tmp
  tmp="$(mktemp -d)"
  curl -fsSL "${url}" -o "${tmp}/${name}.tar.gz"
  verify_sha256 "${tmp}/${name}.tar.gz" "${sha256}"
  tar xzf "${tmp}/${name}.tar.gz" -C "${tmp}"
  install -m 0755 "${tmp}/${name}" "${INSTALL_DIR}/${name}"
  rm -rf "${tmp}"
}

install_tool kustomize "${KUSTOMIZE_VERSION}" "kustomize version" \
  "${KUSTOMIZE_URL}" "${KUSTOMIZE_SHA256}"
install_tool kubeconform "${KUBECONFORM_VERSION}" "kubeconform -v" \
  "${KUBECONFORM_URL}" "${KUBECONFORM_SHA256}"

validate() {
  local dir="$1"
  echo "== validating ${dir} =="

  # Capture first: `local summary=$(...)` would swallow kubeconform's failure
  # into `local`'s own status, and `set -e` would exit before printing it.
  local summary rc=0
  summary="$(
    kustomize build "${REPO_ROOT}/${dir}" | kubeconform -strict -summary \
      -kubernetes-version "${KUBERNETES_VERSION}" \
      -schema-location default \
      -schema-location "${CRD_SCHEMA_LOCATION}"
  )" || rc=$?
  echo "${summary}"
  if [ "${rc}" -ne 0 ]; then
    echo "kubeconform failed for ${dir} (exit ${rc})" >&2
    exit "${rc}"
  fi

  local valid
  valid="$(echo "${summary}" | sed -n 's/.*Valid: \([0-9]*\).*/\1/p')"
  if [ -z "${valid}" ] || [ "${valid}" -eq 0 ]; then
    echo "no valid resources found in ${dir}" >&2
    exit 1
  fi
}

validate "k8s/base"

echo "k8s-validate: OK"
