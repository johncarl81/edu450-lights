# tools

## `extract_from_drone_test.sh`: update from the design repository

The board was designed in a larger private repository (drone_test, branch `lights-power-board`). Until the design
moves here for good, changes made there are brought over with:

```bash
tools/extract_from_drone_test.sh                     # up to the branch tip
tools/extract_from_drone_test.sh --commit <sha>      # up to a given upstream commit
```

It clones the source, keeps only the paths in [`extract/paths.txt`](extract/paths.txt) (moved into this layout), and
applies the text rewrites in [`extract/replacements.txt`](extract/replacements.txt) (old paths, home-directory paths).
It then applies the upstream changes since the commit recorded in [`extract/IMPORTED`](extract/IMPORTED) three-way, so
edits made here to the same files are kept, and makes one commit:
`Update board from drone_test <short sha>: <summary>`. No upstream history is copied.

- **Conflicts:** it stops with them marked; resolve, `git add`, then `git commit -F .git/IMPORT_MSG`.
- **Warnings:** it lists lights-related files upstream that `paths.txt` doesn't keep yet.
- **Needs:** git and git-filter-repo (or uv, which runs it through `uvx`). The working tree must be clean.
