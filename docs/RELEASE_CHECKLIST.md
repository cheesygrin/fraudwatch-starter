# Release checklist

Run this before any repo that touched real data becomes public. It applies to this repo's first release and to anyone publishing a fork.

## The rule

Never make a working repo public. Git remembers everything ever committed, including files you deleted. Start a new empty repo and copy clean files into it one at a time.

## Before the first public push

- [ ] The public repo was created empty. No history was imported from a private repo.
- [ ] Files were copied in by allowlist: someone read each file before it went in.
- [ ] A blocklist was built from every private source: lead database, packets, drafts, notes, work logs.

      python tools/build_blocklist.py <private paths...> --out <path outside any repo>

- [ ] Full check passes, including history:

      python tools/leakcheck.py . --blocklist <path> --history

- [ ] A second person or a second model that did not do the port read every prompt, fixture, test, and doc looking for real names, places, and case details.
- [ ] Fixtures are synthetic and use the safe forms in PACK_SPEC.
- [ ] No screenshots, PDFs, spreadsheets, or database files are tracked.
- [ ] No machine names, usernames, internal hostnames, private IP addresses, or home folder paths.
- [ ] No contact details beyond what the owner chose to publish.
- [ ] Commit messages were read too.
- [ ] Nothing in the repo says what was filed, with whom, or about whom.

## Every push after that

- [ ] The pre-push hook runs `leakcheck` with your blocklist (see below).
- [ ] CI runs `leakcheck --patterns-only` on every pull request. CI cannot see your blocklist, so it catches secrets and identifiers but not names. The local hook is the real gate.

### Pre-push hook

Save as `.git/hooks/pre-push` and make it executable:

```sh
#!/bin/sh
exec python3 tools/leakcheck.py . --blocklist "$FW_BLOCKLIST" --history
```

Set `FW_BLOCKLIST` to the path of your blocklist file in your shell profile.

## If something leaks anyway

1. Make the repo private at once.
2. Assume the content was copied. Rotate any exposed key or password.
3. Rewrite history to remove it, or delete the repo and start a new one from clean files.
4. Add the leaked term to your blocklist and find out why the check missed it.
