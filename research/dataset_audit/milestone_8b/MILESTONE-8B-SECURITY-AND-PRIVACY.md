# Milestone 8B security and privacy

The live workflow uses the ignored coordinator-only 8A tree. Files remain on the
local filesystem. The release ZIP contains only role-allowlisted artifacts.
Private mapping, HMAC key, source hashes, original IDs, approval documents,
participant details, publisher labels and model data stay out of the ZIP.
The adjudicator receives the minimal disputed evidence first. Peer rationales
and line references appear only in the separate post-lock ADJ bundle. E1 and E2
never receive each other's decisions through this workflow.

The coordinator runs the CLI using the protected OS account. On Windows, the
CLI checks the root DACL and descendant grants/owners for the coordinator and
SYSTEM, rejects reparse points, and stages journal files under inherited
restrictions. On POSIX the coordinator root requires owner-only permissions.
The workspaces and transfer accounts outside this CLI must be provisioned and
tested by the institution. Distinct registry identities and origin attestations
are necessary. They cannot prove that two people worked independently or never
had prior exposure.

Do not grant evaluator accounts access to the coordinator tree. Never use an
unauthenticated share, repository, open link, public export or automatic email.
Keep approvals, receipts, responses and transfers under the reviewed retention
and incident policies. The byte locks and chained events detect ordinary edits,
missing interior events and partial publication. A privileged owner can rewrite
or roll back local storage. The journal is neither WORM storage nor a digital
signature, and its timestamps are local records. Preserve independent
institutional custody and authenticated transfer evidence as policy requires.

An automated privacy scan cannot clear a source. Manually review all 50 original
sources without modifying them. The interpretation memo and free-text rationales
also need human privacy review before approved disclosure. The private 8C export
can still contain identifying prose even though it excludes identity fields.
Pause and refer unresolved privacy, authority or blinding incidents to the
responsible institutional reviewer. Windows local ACLs do not replace an
institutional research-security assessment.
