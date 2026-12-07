# Saved views

A saved view is a named filter of issues that Beadsmith keeps as data, with a
full history in its own state database. Everyone who opens one sees it
through their own account. The decision and its rules are in
[ADR-0025](../specs/decisions/0025-grown-capabilities.md); v2 kept saved
views and removed the catalog surfaces and sandboxed apps that ADR also
described
([ADR-0026](../specs/decisions/0026-v2-control-plane-without-in-app-ai.md)).

A view holds a scope (one project or all), filters, a sort and a
presentation (parade, list or board). It never holds SQL. Each view lives at
`/views/<slug>`, and **Views** in the rail lists them: name, project, who
wrote it, last change, and who can see it.

## Saving a view

On a project page, set the filters you want (status, type, priority, label,
assignee, text) and choose **Save view**. The view keeps the filters and the
presentation and runs through the same read path as the project page. An
all-projects view reads every project you can see, and says so when it skips
one it cannot read. Table sorting is not part of the URL, so it is not saved.

On a view's page its owner can **Edit** the name, description and filters, or
**Open in project** to change the filters there and save them as a new
revision.

## Who sees what

- **New views are private.** A view is visible to its owner alone until an
  admin publishes it. Publishing shares one revision: members see that
  revision, and the owner keeps editing the latest.
- **Every view runs as the viewer.** A view has no authority of its own: an
  admin's view opened by a member reads only what that member can read.
- **Every change is a revision.** Each create, edit and revert adds one, with
  its author. The owner sees the history on the view's page and can revert,
  publish, unpublish or delete it. Revisions First Mate wrote before v2 still
  show it as their author.

Views written before v2 as catalog surfaces or sandboxed apps stay in the
state database but no longer open.
