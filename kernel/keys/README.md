# Kernel signing keys

Only public keys live here:

- `zeta-secureboot.der`: the Secure Boot certificate. The installer and `zeta kernel` enrol it
  with `mokutil --import`; shim then boots kernels signed with it.
- `RPM-GPG-KEY-zeta`: the key dnf checks kernel-zeta RPMs against.

The private keys are made once with `make-keys.sh`, on the owner's own computer, and only exist
there (backed up offline) and in the GitHub Actions secrets `ZETA_SB_KEY`, `ZETA_SB_CERT` and
`ZETA_GPG_KEY`.
