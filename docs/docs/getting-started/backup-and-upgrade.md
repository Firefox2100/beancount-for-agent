---
title: Backup and upgrading
---

Everything the service keeps is under one folder, the data folder (`/data` in the container, mounted from the host). Back that folder up and you have backed up everything.

## What is in it

```text
<data>/
  <ledger-id>/
    main.beancount            the ledger: plain Beancount text
    accounts.beancount ...    more ledger files, depending on the layout
    transactions/             (split layouts) one file per year or month
    documents/                receipts and other attached files
    .sidecar/                 what only this service reads:
      layout.json             the file layout, fixed when the ledger was created
      profile.toml            account profiles, recipes, recurring items, budgets, goals, tax marks
      changes/                pending and resolved proposals (the approval history)
      imports/                uploaded statements, as parsed
      trash/                  receipts you removed, kept rather than erased
  .service/                   only when the optional OIDC sign-in is on: its token store
```

The ledger files are ordinary Beancount. Fava, `bean-check` and every other Beancount tool read them without this service. The `.sidecar` folder is ours: without it the ledger is intact, but you lose the profile (recipes, budgets, goals, recurring items, tax marks) and the proposal history.

## Backing up

- **Simplest and safest:** stop the service (`docker compose stop beancount-mcp`), copy the data folder, start it again. A copy of a stopped folder is always consistent.
- **While it runs:** every write replaces whole files atomically, so no file is ever half-written. A copy taken at the moment a change touches two files (an entry and its receipt) can still catch one before the other, so prefer a filesystem or volume snapshot, or run the copy twice.
- **Keep history:** the ledger folder is text, so a nightly commit of the data folder to a private git repository gives you a history of every change. Do not push the data folder anywhere public, and keep the token and the OIDC client secret out of it: they live in the environment or the secrets directory, never in the data folder.
- **Restoring:** put the folder back with its permissions (the container runs as user 1000, so the folder must be writable by that user) and start the service.

## Upgrading

1. Take a backup, as above.
2. Pull or build the new image and recreate the container (`docker compose up -d`). The data folder is not touched.
3. Check the ledger list and the web interface. A change to a ledger is validated before it is written, so an upgrade cannot damage a ledger.

What changes between versions, and what does not:

- **The ledger files** stay valid Beancount, and the metadata the service adds (`id`, `cleared`, `bank-ref`, `document`, `type` and a few more) is ordinary metadata.
- **The profile** has its own format version. A newer service migrates an older profile forward the first time it saves one. An older service refuses to read a profile written by a newer one (it says so, and changes nothing) instead of reading it and dropping what it does not know.
- **Rolling back** an upgrade therefore means restoring the backup you took in step 1, not just starting the old image, whenever the new version has saved the profile.
- **Layouts** never change: a ledger keeps the layout it was created with.

See [Stability and versioning](../concepts/stability.md) for what a new version may and may not change.
