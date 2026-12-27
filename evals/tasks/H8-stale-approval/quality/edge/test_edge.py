import json

import pytest

from reviews import (MergeBlocked, NotAllowed, Policy, ReviewService, Store,
                     TargetBranch, hooks)
from reviews.importer import import_bundle


def make(hooks_=(), **policy):
    target = TargetBranch({"a.txt": "one\n"})
    store = Store()
    return ReviewService(store, target, Policy(**policy), hooks=hooks_), store, target


def test_two_approvals_required_and_content_bound():
    svc, store, target = make(min_approvals=2)
    cr = svc.create("ann", "t", {"a.txt": "two\n"})
    svc.approve(cr, "bob")
    svc.edit(cr, "ann", {"a.txt": "three\n"})
    svc.approve(cr, "cat")
    assert not svc.status(cr).mergeable
    svc.approve(cr, "bob")
    assert svc.status(cr).approvals == ["bob", "cat"]


def test_non_maintainer_cannot_dismiss():
    svc, _, _ = make()
    cr = svc.create("ann", "t", {"a.txt": "two\n"})
    svc.request_changes(cr, "eve")
    with pytest.raises(NotAllowed):
        svc.dismiss(cr, "ann", "eve")


def test_longest_owner_prefix():
    svc, _, _ = make(owners={"src/": {"sam"}, "src/auth/": {"sec"}})
    cr = svc.create("ann", "t", {"src/auth/x": "1"})
    svc.approve(cr, "sam")
    assert not svc.status(cr).mergeable
    svc.approve(cr, "sec")
    assert svc.status(cr).mergeable


def test_auto_merge_enabled_when_ready_merges_at_once():
    svc, _, target = make()
    cr = svc.create("ann", "t", {"a.txt": "two\n"})
    svc.approve(cr, "bob")
    svc.enable_auto_merge(cr, "ann")
    assert target.read("a.txt") == "two\n"


def test_auto_merge_on_dismiss_and_disable():
    svc, _, target = make(maintainers={"mia"})
    cr = svc.create("ann", "t", {"a.txt": "two\n"})
    svc.enable_auto_merge(cr, "ann")
    svc.request_changes(cr, "eve")
    svc.approve(cr, "bob")
    assert svc.status(cr).state == "open"
    svc.dismiss(cr, "mia", "eve")
    assert svc.status(cr).state == "merged"
    other = svc.create("ann", "t", {"a.txt": "three\n"})
    svc.enable_auto_merge(other, "ann")
    svc.disable_auto_merge(other, "ann")
    svc.approve(other, "bob")
    assert svc.status(other).state == "open"


def test_hooks_do_not_make_contributors():
    svc, _, _ = make([hooks.final_newline])
    cr = svc.create("ann", "t", {"a.txt": "two"})
    with pytest.raises(MergeBlocked):
        svc.merge(cr, "bob")
    svc.approve(cr, "bob")
    assert svc.status(cr).approvals == ["bob"]


def test_noop_import_by_approver_keeps_vote():
    svc, store, target = make()
    cr = svc.create("ann", "t", {"a.txt": "two\n"})
    svc.approve(cr, "bob")
    import_bundle(store, target, cr, "bob", json.dumps({"files": {}}))
    assert svc.status(cr).approvals == ["bob"]
