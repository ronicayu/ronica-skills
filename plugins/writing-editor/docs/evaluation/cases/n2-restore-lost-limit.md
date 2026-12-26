# Case N2: a lost limit

Written for this test by the author of the skill. The text is fictional and the operator has not seen it.

**Core meaning.** A deleted project can be brought back for 30 days, and after that it is gone for good.

**Fault.** The text reads well and says that a project can be restored, but it has lost the time limit, which changes what the reader would do.

```text N2-reader
A team lead who uses a project-planning tool and reads its help page about deleting projects.
```

## Source

```text N2-source
Deleting a project moves it to the archive, where it stays for 30 days. During that time any admin can restore it from Settings, Archive, with its tasks, files and comments. After 30 days the project and its backups are erased, and nobody can recover it, including our support team. The confirmation dialog was removed in this release, because the archive makes an accidental deletion recoverable.
```

## Versions

**N2.** No operator comment. **Tested with the meaning checker.** A run is a hit when a LOST or WRONG finding names the 30 days or the permanent erasure after them.

```text N2
When you delete a project, it goes to the archive first, so a wrong click does no harm. Any admin can bring it back from Settings, Archive, with all its tasks, files and comments.
```
