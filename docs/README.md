# Docs

## One home for each kind of document

- **This folder** holds how Argus works today: architecture, setup, the plugin guide, protocols, restore,
  controls and status. It is versioned with the code and changes in the same pull request as the code it
  describes, so `git log docs/` is its history.
- **Claude Docs** (Sas's Claude project) holds plans, designs that are still being decided and night reports. When
  a plan is built, what it taught goes into the pages here, and the plan is not copied into this repo.
- **`superpowers/specs/`** are design records of what was built. They are kept as they were written and are not
  updated. `superpowers/plans/` are the step-by-step build plans for those designs, kept the same way.
- **`archive/`** holds old plans that are finished or replaced. They are records and are not updated.

Each document has one home, so nothing is updated twice.

## What is here

[docs-index.md](docs-index.md) lists every document with a one-line status, the archive and the diagrams.
[roadmap.md](roadmap.md) says what is done, what is in progress and what is next.

| Start here | |
| --- | --- |
| How Argus works | [architecture.md](architecture.md) |
| Set it up | [setup.md](setup.md) |
| Write a plugin | [plugin-guide.md](plugin-guide.md) |
| What is next | [roadmap.md](roadmap.md) |

**Versions:** documents use `MAJOR.MINOR` (minor = a section or decision changed, major = a reversed decision).
Diagrams have an ID that never changes and a version that goes up when the picture changes. The rules are in
[docs-index.md](docs-index.md).
