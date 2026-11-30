---
title: Releasing
---

A release is a tag. Pushing `v1.2.3` runs the release workflow, which builds and publishes everything at version `1.2.3`. Nothing else starts a release, and CI is not part of it.

## What is released, and where

| Artifact | Where it goes | How a user gets it |
| --- | --- | --- |
| The service | Docker Hub, `firefox2100/beancount-mcp` | `docker pull firefox2100/beancount-mcp:1.2.3` |
| The service with receipt reading | the same repository, tags ending in `-ocr` | `docker pull firefox2100/beancount-mcp:1.2.3-ocr` |
| The DeepSeek Harness plugin | npm, `dsh-beancount` | installed from npm by DSH |
| The Claude Code plugin | the repository, at the tag | `claude plugin marketplace add Firefox2100/beancount-for-agent#v1.2.3` |
| The Codex plugin | the repository, at the tag | `codex plugin marketplace add Firefox2100/beancount-for-agent --ref v1.2.3` |
| The Python distribution | attached to the GitHub release | for people who run from a wheel |
| The documentation | GitHub Pages, deployed from `main` on its own | the website |

Tags on the image are `1.2.3`, `1.2`, `1` (not for 0.x) and `latest`, with an `-ocr` suffix on the variant that reads receipts. A pre-release such as `1.2.3-rc.1` gets only its exact tag, and goes to npm under `next`.

Every package carries the same version, even when its own code did not change. Plugins read their version from their own files, so the number has to be written into them before the tag.

## Cutting a release

1. Make sure the `Unreleased` section of `CHANGELOG.md` says what changed.
2. `uv run python scripts/release.py 1.2.3` writes the version into every package, turns `Unreleased` into `1.2.3` with today's date, and checks both. It commits and tags nothing.
3. Read the diff and commit it.
4. Look at CI. If it is red you decide: fix it first, or release anyway.
5. `git tag v1.2.3 && git push origin v1.2.3`.

The workflow then checks that the tag names the version in every file and that the changelog has notes for it, builds the Python distribution, the npm package and both images (and starts each to see that it reports the tag's version), and only then publishes. A build that cannot be made stops that artifact only; the checks are about whether the release is possible, not about the tests.

## CI and the release are separate

CI (`ci.yml`) runs the tests, checks the contract, the generated reference pages, the versions and the documentation build, and builds the image. It runs on `main` and on pull requests, and it publishes nothing. The release workflow does not wait for it or read its result: a red CI is something you see and weigh before you tag, and tagging anyway is your decision.

The publishing jobs (Docker Hub, npm, the GitHub release) do not depend on one another. If npm is not ready the images and the release are still published, and each job can be re-run on its own: it skips what is already there. To resume a partial release, run the workflow again from the Actions tab against the same tag.

## One-time setup

- **Docker Hub.** Add the repository secrets `DOCKERHUB_USERNAME` and `DOCKERHUB_TOKEN`, a token that can push to `firefox2100/beancount-mcp`.
- **npm.** A trusted publisher can only be configured for a package that already exists, so the first version is published by hand, **before** you push its tag:

  ```bash
  uv run python scripts/release.py 1.0.0          # versions and changelog, then commit
  pnpm install --frozen-lockfile
  pnpm --filter dsh-beancount pack --pack-destination /tmp
  npm publish /tmp/dsh-beancount-1.0.0.tgz --access public     # asks for your npm login and one-time code
  ```

  Then, on npmjs.com, open the package's settings and add this repository and the workflow file `release.yml`, as its trusted publisher. When you push the tag the npm job finds the version already there and does nothing, so it passes; from the next version on, tags publish with no token and with provenance (a hand publish has none). If you tag first, the npm job cannot publish (no trusted publisher yet): it ends with a warning and a note in the job summary instead of failing, and the other jobs finish as usual. Publish by hand, or configure the publisher and re-run that job. The runner needs npm 11.5.1 or newer, which the workflow checks.

## After the first release

Change the quick start to pull the published image instead of building it, and add the install commands above where the guides still show a local checkout.
