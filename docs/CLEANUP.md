# What was removed from the demo Vault

Run on 2026-12-15 18:03, by the phase 0.7.1
cleanup pass.

## The short version

The files in the screenshots were **never in the user's own Vault**. They were
in the demo Vault that our browser tests build at `/tmp/domtest/vault3`, which
is where every screenshot of this project has been taken. Fono has only ever
opened a Vault under the system temporary directory on our side, and the
package we ship contains no Vault at all.

The demo Vault was still a mess, and the screenshots made it look like his.
So it was cleaned, and the naming that produced it was fixed.

## Backup

Before anything was deleted the whole folder was archived to `vault3-20261215-180358.tar.gz`
(`/tmp/domtest/backups/vault3-20261215-180358.tar.gz`), 19 KB. Nothing is unrecoverable.

## Removed

- `Notes/Everything page mxovk0ci.md`
- `Notes/Everything page mxovkbxv.md`
- `Notes/Everything page.md`
- `Notes/Live test mxo0h4qc.md`
- `Notes/Live test.md`
- `Notes/Raw test mxo0h4qc.md`
- `Notes/Raw test.md`
- `Notes/Rich page.md`
- `Notes/Toolbar test mxo0h4qc.md`
- `Notes/Toolbar test.md`

## Kept, and why

The demo Vault's own seed pages stay: `Home/Welcome.md`,
`Notes/Ideas.md`, `Notes/Coffee.md`, `Notes/Sourdough.md`,
`Notes/Gardening.md`, `Notes/Bees.md`, `Projects/Kitchen Remodel/`,
`Tables/Books.csv`. They are the fixture the tests read, not output.

## Why it will not happen again

1. Collision names are `Page 2`, `Page 3`. No hash, no timestamp, no random
   suffix in a visible name, for files, folders or imported pages.
2. The browser drivers rebuild the demo Vault from `build-vault3.py` before
   every run and create their pages inside it, so a page from an earlier run
   cannot pile up.
3. `backend/app/tests/conftest.py` refuses, loudly, to open any Vault outside
   the system temporary directory. A test that points at a real Vault fails
   with `RealVaultRefused` before anything is written.
