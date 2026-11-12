# Milestone 8C security and privacy

The CLI uses the canonical local 8B journal and a separate ignored
`annotation_private/milestone_8c/` directory. Run it under the authorized
coordinator account. On Windows the existing ACL checks verify the
coordinator-only tree and reject redirection and unrelated grants. On POSIX
the protected root requires owner-only permissions. The coordinator must
verify institutional authority and keep evidence in restricted custody.

Reports and figures contain only aggregate counts and approved criterion
names. Dataset views keep required rationales as private data. A strict schema
excludes identity and source-mapping fields, but personal information may
still appear in free text. Require separate human privacy and release review
before any transfer. Keys, source code, publisher grades, evaluator identity
records and private evidence stay outside the 8C analytical artifacts.

Private output checksums, journal hashes and local permissions support
integrity checks under a trusted coordinator account. They cannot authenticate
a human reviewer, prove independence, or detect a privileged rollback on
their own. Follow the institutional retention and incident procedures.
No transfer, upload, provider invocation or student code execution is part
of this workflow.
