import os

# peprs replaces $VARIABLES in a PEP with values from this process's environment,
# so anything left here can be read by whoever uploads a PEP. Keep only what Python,
# TLS and the model cache need while running. None of these may hold a secret.
KEEP = {
    "HF_HOME",
    "HOME",
    "LANG",
    "LC_ALL",
    "LC_CTYPE",
    "PATH",
    "PYTHONPATH",
    "PYTHONUNBUFFERED",
    "REQUESTS_CA_BUNDLE",
    "SSL_CERT_DIR",
    "SSL_CERT_FILE",
    "TMPDIR",
    "TZ",
}


def clear_environment() -> None:
    """
    Remove every variable that is not in KEEP. Call it once all settings are read:
    a setting read after this gets its default.
    """
    for name in set(os.environ) - KEEP:
        del os.environ[name]
