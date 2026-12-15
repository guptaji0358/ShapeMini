# Known Issues

Record reproducible bugs, limitations, and unresolved technical problems. One file per topic once issues exist.

Status: **no software defects recorded** (no code exists). Verified repository facts and open questions:

- **Verified, open:** `D:\blender` has its index out of sync with HEAD: 21,190 entries staged as deleted and 18 untracked top-level entries (checked 2026-12-15). Symptom: `git status` is unusable there. Do not run `git add`, `git commit`, or `git reset` in that tree until the user explains it. Owner: user.
- **Open question:** Blender backend control reliability (see [D001](../decisions/D001-blender-external-backend.md)).
- **Open question:** IPC mechanism between C++ core and Python runtime (see [../architecture.md](../architecture.md)).

Format for each entry: symptom, reproduction steps, environment, status, and link to the fixing change.
