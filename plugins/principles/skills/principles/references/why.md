# Why

Answer from the record, not from the code. Read the commits that introduced the target and each later change (`git log -S '<text>'`, `git log -L <a>,<b>:<file>`, `git blame -w -C`) and the PR or issue discussion they name, read only. If the trail is thin, read the CHANGELOG, design docs and the issue tracker.

Cite what the authors wrote, with the commit or PR. Mark your own reading `inferred:`. Say what the record does not answer: `record silent: <question>`. For a bug, name the introducing commit (`git log -S`, or `git bisect run` with the repro), or `unknown: <what you tried>`.

Write one line per target: `why: <target>: <commit or PR>: <rationale> | inferred: ... | record silent: ...`. A rationale that still holds is a reason to keep the code, or to ask first.
