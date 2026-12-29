#!/usr/bin/env bash
# Run before creating the virtual environment. No installs or cloud sign-in.
set -u

if [[ $# -gt 1 || ( $# -eq 1 && $1 != --live ) ]]; then
    echo "Usage: bash scripts/check-prerequisites.sh [--live]" >&2
    exit 2
fi

failed=0
fail() {
    printf 'FAIL %s\n' "$1" >&2
    failed=1
}

if version=$(git --version 2>/dev/null) &&
    [[ $version =~ ^git[[:space:]]version[[:space:]]([0-9]+)\.([0-9]+) ]] &&
    (( BASH_REMATCH[1] > 2 || (BASH_REMATCH[1] == 2 && BASH_REMATCH[2] >= 30) )); then
    echo "PASS $version"
else
    fail "Install Git 2.30 or newer and put it on PATH."
fi

if version=$(python3.11 -c '
import ensurepip, sys, venv
if sys.version_info[:2] != (3, 11):
    sys.exit(1)
print(sys.version.split()[0])
' 2>/dev/null); then
    echo "PASS Python $version with venv and ensurepip"
else
    fail "Install Python 3.11 with venv and ensurepip; check python3.11 on PATH."
fi

# Spark prefers JAVA_HOME even when a different java is first on PATH.
java=java
if [[ -n ${JAVA_HOME:-} ]]; then
    java="$JAVA_HOME/bin/java"
fi
if version=$("$java" -version 2>&1) &&
    [[ $version =~ version[[:space:]]\"17([.\"]|-) ]]; then
    echo "PASS ${version%%$'\n'*}"
else
    fail "Install Java 17. Point JAVA_HOME at that JDK or unset it and fix PATH."
fi

if [[ ${1:-} == --live ]]; then
    if version=$(CHECKPOINT_DISABLE=1 terraform version 2>/dev/null) &&
        [[ $version =~ ^Terraform[[:space:]]v1\.([0-9]+)\.[0-9]+([[:space:]]|$) ]] &&
        (( BASH_REMATCH[1] >= 11 )); then
        echo "PASS ${version%%$'\n'*}"
    else
        fail "Install Terraform >= 1.11 and < 2.0 and put it on PATH."
    fi
    if version=$(AZURE_CORE_COLLECT_TELEMETRY=no az version --query '"azure-cli"' -o tsv 2>/dev/null) &&
        [[ $version =~ ^[0-9]+\.[0-9]+ ]]; then
        echo "PASS Azure CLI $version"
    else
        fail "Install Azure CLI and check that az version works."
    fi
fi

if (( failed )); then
    echo "Fix the failed checks and rerun before continuing." >&2
    exit 1
fi
echo "Machine checks passed. No tenant access or permissions tested."
