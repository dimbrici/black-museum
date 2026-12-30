"""Plain-text rendering of a change request for chat notifications."""


def summary(service, cr_id):
    cr = service.store.get(cr_id)
    status = service.status(cr_id)
    lines = [f"#{cr.id} {cr.title} by {cr.author} [{status.state}]"]
    lines.append(f"{len(cr.files)} file(s): " + ", ".join(sorted(cr.files)))
    lines.append("approved by: " + (", ".join(status.approvals) or "nobody"))
    if status.blocking:
        lines.append("blocked by: " + ", ".join(status.blocking))
    for item in status.missing:
        lines.append(f"- {item}")
    if status.auto_merge and status.state == "open":
        lines.append("auto-merge is on")
    return "\n".join(lines)


def history(service, cr_id):
    cr = service.store.get(cr_id)
    return [f"{at:g} {actor}: {action}" for at, actor, action in cr.history]
