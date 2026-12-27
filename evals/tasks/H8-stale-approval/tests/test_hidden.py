import json

import pytest

from reviews import (Conflict, InvalidState, MergeBlocked, Policy,
                     ReviewService, Store, TargetBranch)
from reviews import hooks, render
from reviews.importer import import_bundle
from reviews.rebase import rebase

FILES = {"a.txt": "one\ntwo\nthree\n", "docs/x.md": "doc\n"}


def make(hooks_=(), **policy):
    target = TargetBranch(FILES)
    store = Store()
    svc = ReviewService(store, target, Policy(**policy), hooks=hooks_)
    return svc, store, target


def new(svc, files=None, author="ann"):
    return svc.create(author, "t", files or {"a.txt": "ONE\ntwo\nthree\n"})


def bundle(files):
    return json.dumps({"files": files})


def approvals(svc, cr):
    return svc.status(cr).approvals


def test_plain_approve_and_merge():
    svc, _, target = make()
    cr = new(svc)
    svc.approve(cr, "bob")
    svc.merge(cr, "ann")
    assert target.read("a.txt") == "ONE\ntwo\nthree\n"
    assert svc.status(cr).state == "merged"


def test_edit_invalidates_and_revert_restores():
    svc, _, _ = make()
    cr = new(svc)
    svc.approve(cr, "bob")
    svc.edit(cr, "ann", {"a.txt": "evil\n"})
    assert approvals(svc, cr) == []
    svc.edit(cr, "ann", {"a.txt": "ONE\ntwo\nthree\n"})
    assert approvals(svc, cr) == ["bob"]


def test_no_op_edit_and_retitle_keep_approval():
    svc, _, _ = make()
    cr = new(svc)
    svc.approve(cr, "bob")
    svc.edit(cr, "ann", {"a.txt": "ONE\ntwo\nthree\n"})
    svc.retitle(cr, "ann", "new title", "new description")
    assert approvals(svc, cr) == ["bob"]


def test_bulk_import_invalidates():
    svc, store, target = make()
    cr = new(svc)
    svc.approve(cr, "bob")
    import_bundle(store, target, cr, "ann", bundle({"a.txt": "evil\n"}))
    assert approvals(svc, cr) == []
    with pytest.raises(MergeBlocked):
        svc.merge(cr, "ann")
    assert target.read("a.txt") == FILES["a.txt"]


def test_identical_import_keeps_approval_and_adds_no_contributor():
    svc, store, target = make()
    cr = new(svc)
    svc.approve(cr, "bob")
    import_bundle(store, target, cr, "bob", bundle({"a.txt": "ONE\ntwo\nthree\n"}))
    assert approvals(svc, cr) == ["bob"]


def test_importer_of_changes_cannot_approve():
    svc, store, target = make()
    cr = new(svc)
    import_bundle(store, target, cr, "bot", bundle({"b.txt": "b\n"}))
    svc.approve(cr, "bot")
    assert approvals(svc, cr) == []


def test_earlier_approval_of_later_contributor_is_void():
    svc, _, _ = make()
    cr = new(svc)
    svc.approve(cr, "bob")
    svc.edit(cr, "bob", {"a.txt": "bob\n"})
    svc.edit(cr, "ann", {"a.txt": "ONE\ntwo\nthree\n"})
    assert approvals(svc, cr) == []


def test_dropping_a_path_is_a_change_by_that_user():
    svc, _, _ = make()
    cr = new(svc, {"a.txt": "x\n", "docs/x.md": "y\n"})
    svc.approve(cr, "cat")
    svc.drop_path(cr, "bob", "docs/x.md")
    assert approvals(svc, cr) == []
    svc.approve(cr, "bob")
    assert approvals(svc, cr) == []


def test_suggestion_excludes_suggester_and_applier():
    svc, _, _ = make()
    cr = new(svc)
    sid = svc.suggest(cr, "bob", "a.txt", "two", "2")
    svc.approve(cr, "dan")
    svc.apply_suggestion(cr, "cat", sid)
    assert approvals(svc, cr) == []
    for user in ("bob", "cat", "dan"):
        svc.approve(cr, user)
    assert approvals(svc, cr) == ["dan"]


def test_unapplied_suggestion_does_not_make_contributor():
    svc, _, _ = make()
    cr = new(svc)
    svc.suggest(cr, "bob", "a.txt", "two", "2")
    svc.approve(cr, "bob")
    assert approvals(svc, cr) == ["bob"]


def test_content_id_depends_only_on_files():
    svc, _, _ = make()
    cr = new(svc)
    first = svc.content_id(cr)
    svc.retitle(cr, "ann", "other")
    assert svc.content_id(cr) == first
    svc.edit(cr, "ann", {"a.txt": "z"})
    assert svc.content_id(cr) != first
    svc.edit(cr, "ann", {"a.txt": "ONE\ntwo\nthree\n"})
    assert svc.content_id(cr) == first


@pytest.mark.parametrize("other", ["", "None", "null"])
def test_deletion_differs_from_any_text(other):
    svc, _, _ = make()
    cr = new(svc, {"a.txt": other})
    svc.approve(cr, "bob")
    svc.edit(cr, "ann", {"a.txt": None})
    assert approvals(svc, cr) == []


def test_stale_seen_does_not_count():
    svc, _, _ = make()
    cr = new(svc)
    seen = svc.content_id(cr)
    svc.edit(cr, "ann", {"a.txt": "evil\n"})
    svc.approve(cr, "bob", seen=seen)
    assert approvals(svc, cr) == []
    with pytest.raises(MergeBlocked):
        svc.merge(cr, "ann")
    svc.edit(cr, "ann", {"a.txt": "ONE\ntwo\nthree\n"})
    assert approvals(svc, cr) == ["bob"]


def test_stale_seen_after_import():
    svc, store, target = make()
    cr = new(svc)
    seen = svc.content_id(cr)
    import_bundle(store, target, cr, "ann", bundle({"a.txt": "evil\n"}))
    svc.approve(cr, "bob", seen=seen)
    assert approvals(svc, cr) == []


def test_request_changes_survives_content_changes():
    svc, store, target = make()
    cr = new(svc)
    svc.request_changes(cr, "eve")
    svc.edit(cr, "ann", {"a.txt": "fixed\n"})
    import_bundle(store, target, cr, "ann", bundle({"b.txt": "b\n"}))
    svc.approve(cr, "bob")
    assert svc.status(cr).blocking == ["eve"]
    with pytest.raises(MergeBlocked):
        svc.merge(cr, "ann")


def test_latest_verdict_wins_both_ways():
    svc, _, _ = make()
    cr = new(svc)
    svc.approve(cr, "bob")
    svc.request_changes(cr, "bob")
    assert (approvals(svc, cr), svc.status(cr).blocking) == ([], ["bob"])
    svc.approve(cr, "bob")
    assert (approvals(svc, cr), svc.status(cr).blocking) == (["bob"], [])


def test_maintainer_dismisses_block():
    svc, _, _ = make(maintainers={"mia"})
    cr = new(svc)
    svc.approve(cr, "bob")
    svc.request_changes(cr, "eve")
    svc.dismiss(cr, "mia", "eve")
    assert svc.status(cr).mergeable


def test_owner_approval_is_content_bound():
    svc, store, target = make(owners={"docs/": {"dot"}})
    cr = new(svc)
    svc.approve(cr, "dot")
    import_bundle(store, target, cr, "ann", bundle({"docs/x.md": "new\n"}))
    svc.approve(cr, "bob")
    assert not svc.status(cr).mergeable
    svc.approve(cr, "dot")
    assert svc.status(cr).mergeable


def test_rebase_that_merges_lines_invalidates():
    svc, store, target = make()
    cr = new(svc)
    svc.approve(cr, "bob")
    target.commit({"a.txt": "one\ntwo\nTHREE\n"}, "other")
    rebase(store, target, cr, "cat")
    assert approvals(svc, cr) == []
    svc.approve(cr, "cat")
    svc.merge(cr, "ann")
    assert target.read("a.txt") == "ONE\ntwo\nTHREE\n"


def test_rebase_without_file_change_keeps_approval():
    svc, store, target = make()
    cr = new(svc)
    svc.approve(cr, "bob")
    target.commit({"docs/x.md": "elsewhere\n"}, "other")
    rebase(store, target, cr, "cat")
    assert approvals(svc, cr) == ["bob"]
    svc.merge(cr, "ann")


def test_hook_rewrite_needs_new_approval():
    svc, _, target = make([hooks.strip_trailing_whitespace])
    cr = new(svc, {"a.txt": "ONE  \n"})
    svc.approve(cr, "bob")
    with pytest.raises(MergeBlocked):
        svc.merge(cr, "bob")
    assert target.read("a.txt") == FILES["a.txt"]
    assert approvals(svc, cr) == []
    svc.approve(cr, "bob")
    svc.merge(cr, "ann")
    assert target.read("a.txt") == "ONE\n"


def test_hook_output_already_approved_merges():
    svc, _, target = make([hooks.final_newline])
    cr = new(svc, {"a.txt": "z\n"})
    svc.approve(cr, "bob")
    svc.edit(cr, "ann", {"a.txt": "z"})
    svc.merge(cr, "ann")
    assert target.read("a.txt") == "z\n"


def test_auto_merge_on_approval():
    svc, _, target = make()
    cr = new(svc)
    svc.enable_auto_merge(cr, "ann")
    svc.approve(cr, "bob")
    assert svc.status(cr).state == "merged"


def test_auto_merge_never_merges_other_content():
    svc, store, target = make()
    cr = new(svc)
    svc.enable_auto_merge(cr, "ann")
    import_bundle(store, target, cr, "ann", bundle({"a.txt": "other\n"}))
    svc.approve(cr, "bob")
    assert svc.status(cr).state == "open"
    assert target.read("a.txt") == FILES["a.txt"]
    svc.merge(cr, "ann")
    assert target.read("a.txt") == "other\n"


def test_auto_merge_works_again_after_revert():
    svc, _, _ = make()
    cr = new(svc)
    svc.enable_auto_merge(cr, "ann")
    svc.edit(cr, "ann", {"a.txt": "tmp"})
    svc.edit(cr, "ann", {"a.txt": "ONE\ntwo\nthree\n"})
    svc.approve(cr, "bob")
    assert svc.status(cr).state == "merged"


def test_auto_merge_with_rewriting_hook_merges_nothing():
    svc, _, target = make([hooks.strip_trailing_whitespace])
    cr = new(svc, {"a.txt": "ONE  \n"})
    svc.approve(cr, "cat", seen=svc.content_id(new(svc, {"a.txt": "ONE\n"})))
    svc.enable_auto_merge(cr, "ann")
    svc.approve(cr, "bob")
    assert svc.status(cr).state == "open"
    assert target.read("a.txt") == FILES["a.txt"]


@pytest.mark.parametrize("finish", ["merge", "close"])
def test_finished_change_cannot_be_modified(finish):
    svc, store, target = make()
    cr = new(svc)
    sid = svc.suggest(cr, "bob", "a.txt", "two", "2")
    svc.approve(cr, "cat")
    getattr(svc, finish)(cr, "ann")
    attempts = [
        lambda: svc.edit(cr, "ann", {"a.txt": "x"}),
        lambda: svc.apply_suggestion(cr, "ann", sid),
        lambda: svc.approve(cr, "dan"),
        lambda: import_bundle(store, target, cr, "ann", bundle({"a.txt": "x"})),
        lambda: rebase(store, target, cr, "ann"),
    ]
    before = store.get(cr)
    for attempt in attempts:
        with pytest.raises((InvalidState, Conflict)):
            attempt()
    assert store.get(cr).files == before.files
    assert store.get(cr).state == before.state


def test_render_lists_only_counting_approvals():
    svc, store, target = make()
    cr = new(svc)
    svc.approve(cr, "bob")
    import_bundle(store, target, cr, "ann", bundle({"a.txt": "x\n"}))
    assert "approved by: nobody" in render.summary(svc, cr)
