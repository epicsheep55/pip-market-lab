"""Adversarial journal and rename tests on discrete synthetic files only."""
from contextlib import contextmanager
from hashlib import sha256
import json
import os
from pathlib import Path
import runpy
import tempfile

HERE = Path(__file__).resolve().parent
PROBE = HERE.parent / "probe.py"
PAYLOAD = b"synthetic-original"
OTHER = b"synthetic-revision"
assert len(PAYLOAD) == len(OTHER)


class Interrupted(BaseException):
    """Do not let an Exception-only handler conceal a simulated interruption."""


def load():
    return runpy.run_path(str(PROBE))


def identity(path):
    s = path.stat()
    return s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, sha256(path.read_bytes()).hexdigest()


def write(path, data):
    with path.open("xb") as f:
        f.write(data)


@contextmanager
def fixture(data=PAYLOAD):
    root = Path(tempfile.mkdtemp(dir=HERE, prefix="fault-")).resolve()
    assert root.parent == HERE and root.name.startswith("fault-") and not list(root.iterdir())
    src, pending, ticket, spare = (root / name for name in
                                   ("source.dat", "source.pending", "ticket.json", "owner.tmp"))
    try:
        write(src, data)
        yield root, src, pending, ticket, spare
    finally:
        # No recursion. Only remove the four known files in this owned folder.
        for path in (src, pending, ticket, spare):
            assert root.parent == HERE and path.resolve().parent == root
            path.unlink(missing_ok=True)
        root.rmdir()


def replace_identity(path, spare):
    """Make a different file with the same bytes, size and timestamp."""
    before = identity(path)
    assert path.parent == spare.parent and path.parent.parent == HERE
    write(spare, path.read_bytes())
    os.utime(spare, ns=(before[3], before[3]))
    # Only swap our own synthetic fixture to model the external writer.
    assert identity(path) == before and path.resolve().parent == spare.resolve().parent
    os.replace(spare, path)
    after = identity(path)
    assert before[2:] == after[2:] and before[:2] != after[:2]


def prepare(root, direction):
    api = load()
    api["capture"](root)
    assert api["assess"](root) == "ready"
    if direction == "recover":
        assert api["displace"](root) == "pending"
    return api[direction]


def interrupted(direction, phase, exception):
    with fixture() as (root, src, pending, ticket, _):
        initial = identity(src)
        move = prepare(root, direction)
        journal = identity(ticket)
        seen = []

        def fault(location):
            seen.append(location)
            if location == phase:
                raise exception("synthetic failure")

        try:
            reply = move(root, hook=fault)
        except Interrupted:
            assert exception is Interrupted
        else:
            assert reply == "hold", (direction, phase, reply)
        assert seen[-1] == phase
        restarted = load()
        on_source = (direction == "recover") == (phase == "after_move")
        expected = "ready" if on_source else "pending"
        assert restarted["assess"](root) == expected
        assert identity(src if on_source else pending) == initial
        assert not (pending if on_source else src).exists()
        if not on_source:
            assert restarted["recover"](root) == "ready"
        assert load()["assess"](root) == "ready" and identity(ticket) == journal
        assert not pending.exists() and identity(src) == initial
        return expected


def collision(direction, phase):
    with fixture() as (root, src, pending, ticket, _):
        move = prepare(root, direction)
        journal = identity(ticket)
        origin, target = (src, pending) if direction == "displace" else (pending, src)
        before = identity(origin)
        claimed = {}

        def insert():
            # A writer fills the destination immediately before rename, or
            # reclaims the vacated name after the operation completed.
            owner = origin if phase == "after_move" else target
            write(owner, PAYLOAD)
            os.utime(owner, ns=(before[3], before[3]))
            claimed[owner] = identity(owner)
            assert claimed[owner][2:] == before[2:] and claimed[owner][:2] != before[:2]

        if phase == "already_present":
            insert()
        result = move(root, hook=lambda where: insert() if where == phase else None)
        assert result == "hold" and load()["assess"](root) == "hold"
        assert claimed and all(identity(p) == proof for p, proof in claimed.items())
        original = target if phase == "after_move" else origin
        assert identity(original) == before and identity(ticket) == journal
        # Replaying recovery may not select one side of a collision.
        assert load()["recover"](root) == "hold"
        assert identity(original) == before and all(identity(p) == proof for p, proof in claimed.items())


def owner_edit(kind, timing):
    with fixture() as (root, src, pending, ticket, spare):
        move = prepare(root, "recover")
        journal = identity(ticket)
        original = identity(pending)
        changed = {}

        def alter():
            p = src if timing == "after_move" else pending
            if kind == "same_bytes":
                replace_identity(p, spare)
            else:
                with p.open("r+b") as f:
                    f.write(OTHER)
                os.utime(p, ns=(original[3], original[3]))
                assert identity(p)[:4] == original[:4] and identity(p)[4] != original[4]
            changed[p] = identity(p)

        if timing == "before_call":
            alter()
        result = move(root, hook=lambda where: alter() if where == timing else None)
        assert changed and result == "hold" and load()["assess"](root) == "hold"
        assert identity(ticket) == journal
        # Hold is insufficient if recovery silently promoted a different file.
        same_location = all(p.exists() and identity(p) == after for p, after in changed.items())
        other = pending if timing == "after_move" else src
        assert load()["recover"](root) == "hold"
        return same_location and not other.exists() and all(identity(p) == v for p, v in changed.items())


def capture_checks():
    def expect_refusal(call):
        try:
            result = call()
        except (ValueError, FileExistsError):
            return
        assert result == "hold"

    for n in (0, 1, 4096, 4097):
        with fixture(b"x" * n) as (root, src, pending, ticket, _):
            start = identity(src)
            capture = load()["capture"]
            if n in (0, 4097):
                expect_refusal(lambda: capture(root))
                assert not ticket.exists()
            else:
                capture(root)
                proof = identity(ticket)
                assert load()["assess"](root) == "ready"
                expect_refusal(lambda: capture(root))
                assert identity(ticket) == proof
            assert not pending.exists() and identity(src) == start
    for name in ("source.pending", "ticket.json"):
        with fixture() as (root, src, pending, ticket, _):
            write(root / name, PAYLOAD)
            before = {p: identity(p) for p in (src, pending, ticket) if p.exists()}
            expect_refusal(lambda: load()["capture"](root))
            assert before == {p: identity(p) for p in (src, pending, ticket) if p.exists()}
    return 6


def last_boundary(direction):
    """Insert the destination after both Python checks, at the actual Windows move."""
    with fixture() as (root, src, pending, ticket, _):
        move = prepare(root, direction)
        journal = identity(ticket)
        origin, target = (src, pending) if direction == "displace" else (pending, src)
        before = identity(origin)
        local = move.__globals__
        native = local["move_handle"]
        facts = {}

        def after_checks(handle, destination):
            assert destination == target and not target.exists()
            write(target, PAYLOAD)
            os.utime(target, ns=(before[3], before[3]))
            facts["owner"] = identity(target)
            assert facts["owner"][:2] != before[:2] and facts["owner"][2:] == before[2:]
            try:
                native(handle, destination)
            except OSError as exc:
                facts["move_error"] = exc.winerror
                raise
            raise AssertionError("Windows replaced a conflicting target")

        # Bind only this fresh, in-memory module instance. No source edits.
        local["move_handle"] = after_checks
        try:
            result = move(root)
        finally:
            local["move_handle"] = native
        assert result == "hold" and load()["assess"](root) == "hold"
        assert identity(origin) == before and identity(target) == facts.pop("owner")
        assert identity(ticket) == journal
        assert facts["move_error"] in (80, 183), facts
        return facts


def verify():
    stops, collisions, changes = {}, [], {}
    for direction in ("displace", "recover"):
        for phase in ("before_move", "after_move"):
            for kind in (Interrupted, PermissionError):
                stops[f"{direction}/{phase}/{kind.__name__}"] = interrupted(direction, phase, kind)
        for phase in ("already_present", "before_move", "after_move"):
            collision(direction, phase)
            collisions.append(f"{direction}/{phase}")
    for kind in ("same_bytes", "same_identity"):
        for timing in ("before_call", "before_move", "after_move"):
            changes[kind + "/" + timing] = owner_edit(kind, timing)
    assert all(changes.values())
    return dict(probe=sha256(PROBE.read_bytes()).hexdigest(), synthetic_only=True,
                native_collision={d: last_boundary(d) for d in ("displace", "recover")},
                capture_scenarios=capture_checks(),
                restart_states=stops, collisions_held=collisions, edits_preserved=changes,
                moved_foreign=[k for k, v in changes.items() if not v])


if __name__ == "__main__":
    print(json.dumps(verify(), sort_keys=True))
