from collections.abc import Callable, Collection, Iterable, Iterator
from dataclasses import dataclass, field
from itertools import groupby
from operator import itemgetter
from typing import assert_never

from typing_extensions import override

from vekna.pacts.casts import CastBoard, CastView, EndingLostError, Prompt, RiteView
from vekna.pacts.routing import Action, Routed, Routes, Surface
from vekna.wire import (
    SHORT_ID,
    AdmissionRequested,
    AltarRequested,
    AltarTended,
    AwaitEnded,
    AwaitRequested,
    AwaitWithdrawn,
    CastAdmitted,
    CastCancelRequested,
    CastGoodbye,
    CastHello,
    CastMessage,
    CastQueued,
    CastRefused,
    CastRequested,
    CastSeen,
    CastUpdate,
    CodingSlotGranted,
    CodingSlotReleased,
    CodingSlotRequested,
    DecideClaimed,
    DecideReleased,
    DecideRequested,
    DecideResolved,
    DecideWithdrawn,
    EnqueueAccepted,
    EnqueueRefused,
    EnqueueRequested,
    GrimoireBegin,
    GrimoireEnd,
    LockAcquireRequested,
    LockDenied,
    LockGranted,
    LockReleased,
    RiteDelta,
    RiteFinished,
    RiteStarted,
    RunRecord,
    TreeBlocked,
    TreeFreed,
    VigilsRequested,
    VigilsState,
    WireMessage,
)

_LOCKS_LATER = "locks are not built yet"
_NO_CAST = "no such cast"
_NO_RITE = "no such rite"
_NO_PROMPT = "no such prompt"
_NO_PEER = "the cast is not connected"
_NOT_RUNNING = "no such running cast"
_SLOTS_ELSEWHERE = "coding slots are the circle's"
_QUEUE_ELSEWHERE = "the queue is the circle's"
_NO_AWAIT = "no such await"
_CLAIMED_ELSEWHERE = "another surface has claimed the prompt"
_STARTS_NOTHING = "this daemon starts no casts"
_KEEPS_NO_POOL = "this daemon keeps no worktree pool"
_NOT_FAILED = "no such failed cast"
_PAST_KEPT = "more ended casts than the number kept"
_NOT_BLOCKED = "the cast left no such tree blocked"
_LOCKS = (LockAcquireRequested, LockGranted, LockDenied, LockReleased)
_SLOTS = (CodingSlotRequested, CodingSlotGranted, CodingSlotReleased)
_ENQUEUES = (EnqueueRequested, EnqueueAccepted, EnqueueRefused)
_ELSEWHERE = (*_LOCKS, *_SLOTS, *_ENQUEUES)
# What a view is made of: every update but the ones above.
_Viewed = (
    CastGoodbye
    | CastQueued
    | GrimoireBegin
    | GrimoireEnd
    | RiteStarted
    | RiteDelta
    | RiteFinished
    | DecideRequested
    | DecideResolved
    | DecideWithdrawn
    | DecideClaimed
    | DecideReleased
    | TreeBlocked
    | TreeFreed
    | AwaitRequested
    | AwaitEnded
    | AwaitWithdrawn
)


# A hub with no journal and one with a journal that does nothing behave the
# same, so the default is the second and every use site is one straight line.
def _unrouted(_: Routed) -> None:
    pass


def _none_held() -> Collection[str]:
    return ()


def _unjournalled(_: CastMessage) -> None:
    pass


# What decides which ended casts the hub may drop.
@dataclass
class _Keeping:
    # How many ended casts are held; none is all of them. A surface is
    # replayed every cast held, so a daemon holding all of them sends a
    # late window its whole life.
    kept: int | None
    # The ended casts whose goodbye the journal could not close: the run
    # record may still say `running`, so the view alone knows how they ended.
    endings_lost: set[str] = field(default_factory=set)
    # The casts whose process the circle has not seen out: a tree left blocked
    # is said after the goodbye, and dropped if the view is gone by then.
    # shortcut: read, never told, so a cast let go is forgotten at the next
    # ending, not at once; the circle tells the hub if that view ever costs.
    held: Callable[[], Collection[str]] = _none_held


# The daemon's whole model of what is happening. It holds views, not frames: a
# surface arriving late is sent a replay derived from the view, so a cast that
# has been streaming for an hour costs one screenful to catch up on rather than
# an hour of scrollback.
# ponytail: one hub, no locking — the socket server drives it from a single
# event loop. Per-cast locking is the upgrade if it ever runs threaded.
class Hub(CastBoard, Routes):
    def __init__(
        self,
        *,
        on_routed: Callable[[Routed], None] = _unrouted,
        on_journal: Callable[[CastMessage], None] = _unjournalled,
        kept: int | None = None,
        held: Callable[[], Collection[str]] = _none_held,
    ) -> None:
        self._keeping = _Keeping(kept=kept, held=held)
        self._casts: dict[str, CastView] = {}
        self._surfaces: list[Surface] = []
        # The connection each cast is on, which is how the daemon writes back to
        # one: an answer from a surface, a slot.
        self._peers: dict[str, Surface] = {}
        self._on_routed = on_routed
        self._on_journal = on_journal
        # The surface holding each claimed prompt, by cast and request. The view
        # keeps the claim id every surface is told; only the daemon knows the
        # holder.
        self._claims: dict[tuple[str, str], Surface] = {}

    @property
    def casts(self) -> dict[str, CastView]:
        return self._casts

    def attach_surface(self, surface: Surface) -> None:
        self._surfaces.append(surface)
        for message in self._replay():
            surface.send(message)
        self._say(kind="surface_hello", cast_id=None, action="attached")

    # A claim dies with the surface that made it, or the prompt would wait on a
    # window nobody has open: the answerer it took over takes it back.
    def detach_surface(self, surface: Surface) -> None:
        if surface in self._surfaces:
            self._surfaces.remove(surface)
        self._say(kind="surface_hello", cast_id=None, action="detached")
        for (cast_id, request_id), holder in list(self._claims.items()):
            if holder is surface:
                del self._claims[cast_id, request_id]
                self._handed(DecideReleased(cast_id=cast_id, request_id=request_id))

    def open_cast(self, cast_id: str, peer: Surface) -> None:
        self._peers[cast_id] = peer

    # A cast that reattached has a newer peer by the time its old connection
    # goes, and that one is the one to keep.
    def close_cast(self, cast_id: str, peer: Surface) -> None:
        if self._peers.get(cast_id) is peer:
            del self._peers[cast_id]

    # Whether it reached the cast. A peer whose socket has gone is dropped the
    # same way a surface is.
    def tell(self, cast_id: str, message: WireMessage) -> bool:
        if (peer := self._peers.get(cast_id)) is None:
            return False
        try:
            peer.send(message)
        except OSError:
            del self._peers[cast_id]
            return False
        return True

    @override
    def request(self, surface: Surface, request: CastRequested) -> None:
        del request
        surface.send(CastRefused(reason=_STARTS_NOTHING))

    @override
    async def altar(self, request: AltarRequested) -> AltarTended | CastRefused:
        del request
        return CastRefused(reason=_KEEPS_NO_POOL)

    @override
    async def admit(self, request: AdmissionRequested) -> CastAdmitted | CastRefused:
        del request
        return CastAdmitted()

    @override
    async def queue(self, request: CastRequested) -> CastQueued | CastRefused:
        del request
        return CastRefused(reason=_STARTS_NOTHING)

    # A window's hub keeps no vigils.
    @override
    def vigils(self, request: VigilsRequested) -> VigilsState:
        del request
        return VigilsState(paused=False)

    # Forwarded, not applied: the cast's own `DecideResolved` is what closes the
    # prompt, so the journal and every surface hear one answer, from the cast
    # that took it. A prompt that is not open — answered already, withdrawn,
    # never asked — goes nowhere, and neither does one to a prompt another
    # surface has claimed. Unclaimed, any surface's answer goes: the cast takes
    # whichever comes first, its own terminal's or this one.
    def answer(self, surface: Surface, resolved: DecideResolved) -> None:
        view = self._casts.get(resolved.cast_id)
        if view is None or resolved.request_id not in view.waiting:
            self._drop(resolved, reason=_NO_PROMPT)
        elif (
            view.waiting[resolved.request_id].claim_id is not None
            and self._claims.get((resolved.cast_id, resolved.request_id)) is not surface
        ):
            self._drop(resolved, reason=_CLAIMED_ELSEWHERE)
        elif not self.tell(resolved.cast_id, resolved):
            self._drop(resolved, reason=_NO_PEER)
        else:
            self._say(kind=resolved.kind, cast_id=resolved.cast_id, action="applied")

    # Forwarded, not applied: the cast cancels itself and says so in its
    # goodbye. One not running has nothing to cancel, and one that is not
    # connected cannot be told; either way the surface that asked hears why.
    @override
    def cancel(self, surface: Surface, cancel: CastCancelRequested) -> None:
        self.forward_cancel(surface, cancel)

    # `cancel`, saying whether it was forwarded, which is what the daemon makes
    # good on if the cast does not listen.
    def forward_cancel(self, surface: Surface, cancel: CastCancelRequested) -> bool:
        view = self._casts.get(cancel.cast_id)
        if view is None or view.status != "running":
            refused = _NOT_RUNNING
        elif not self.tell(cancel.cast_id, cancel):
            refused = _NO_PEER
        else:
            self._say(kind=cancel.kind, cast_id=cancel.cast_id, action="applied")
            return True
        self._drop(cancel, reason=refused)
        surface.send(
            CastRefused(reason=f"not cancelled {cancel.cast_id[:SHORT_ID]}: {refused}")
        )
        return False

    # Said to every surface as the cast's goodbye again: a surface that predates
    # `seen` reads the ending it already has. Not journaled.
    @override
    def mark(self, request: CastSeen) -> CastGoodbye | CastRefused:
        view = self._casts.get(request.cast_id)
        if view is None or view.ended is None or not view.failed:
            self._drop(request, reason=_NOT_FAILED)
            return CastRefused(
                reason=f"not marked {request.cast_id[:SHORT_ID]}: {_NOT_FAILED}"
            )
        view.ended = view.ended.model_copy()
        view.ended.seen = request.seen
        self._fan_out(view.ended)
        self._say(kind=request.kind, cast_id=request.cast_id, action="applied")
        self._forget()
        return view.ended

    # A cast read back from a journal. One the hub already holds stands: what
    # the daemon says of a cast is newer than what the journal kept.
    def recall(self, view: CastView) -> None:
        self._casts.setdefault(view.hello.cast_id, view)

    # Told to every surface and to the cast, so whoever was answering it stops.
    def claim(self, surface: Surface, claimed: DecideClaimed) -> None:
        view = self._casts.get(claimed.cast_id)
        if view is None or claimed.request_id not in view.waiting:
            self._drop(claimed, reason=_NO_PROMPT)
        else:
            self._claims[claimed.cast_id, claimed.request_id] = surface
            self._handed(claimed)

    # Only the holder lets go: a claim it did not make is somebody else's.
    def release(self, surface: Surface, released: DecideReleased) -> None:
        view = self._casts.get(released.cast_id)
        if view is None or released.request_id not in view.waiting:
            self._drop(released, reason=_NO_PROMPT)
        elif self._claims.get((released.cast_id, released.request_id)) is not surface:
            self._drop(released, reason="the claim is not this surface's")
        else:
            del self._claims[released.cast_id, released.request_id]
            self._handed(released)

    # The cast first: a surface the claim finds gone lets go of it on the way
    # out, and the cast has to hear that release after the claim, not before.
    def _handed(self, message: DecideClaimed | DecideReleased) -> None:
        self.tell(message.cast_id, message)
        self.apply(message)

    def apply(self, message: CastMessage) -> None:
        view = self._casts.get(message.cast_id)
        if isinstance(message, CastHello):
            view = self._casts[message.cast_id] = CastView(hello=message)
            self._keeping.endings_lost.discard(message.cast_id)
        elif view is None:
            self._drop(message, reason=_NO_CAST)
            return
        elif (refused := _refusal(view, message)) is not None:
            self._drop(message, reason=refused)
            return
        self._unclaim(message)
        failure = self._accept(message)
        if isinstance(message, CastGoodbye) and isinstance(failure, EndingLostError):
            self._keeping.endings_lost.add(message.cast_id)
        if isinstance(message, (CastGoodbye, TreeFreed, AwaitEnded, AwaitWithdrawn)):
            self._forget()

    # The oldest ended casts past the number kept go; the journal still has
    # them. Run whenever a cast becomes forgettable: it ends, its failure is
    # marked seen, its blocked tree is freed, or the cast awaiting it stops.
    # A cast another still awaits stays, and so does one the circle has not
    # seen out. One whose ending the journal lost stays until the daemon
    # stops: the view is the only place that knows how it ended, and a cast
    # that awaits it later reads it here.
    def _forget(self) -> None:
        if (kept := self._keeping.kept) is None:
            return
        held = {
            *self._keeping.held(),
            *self._keeping.endings_lost,
            *(
                request.child
                for view in self._casts.values()
                for request in view.on_children.values()
            ),
        }
        past = [
            cast_id
            for cast_id, view in self._casts.items()
            if view.forgettable and cast_id not in held
        ]
        for cast_id in past[: max(len(past) - kept, 0)]:
            del self._casts[cast_id]
            self._say(
                kind="cast_goodbye",
                cast_id=cast_id,
                action="forgotten",
                reason=_PAST_KEPT,
            )

    # A claim ends with its prompt, however the prompt ends: answered,
    # withdrawn, the cast gone or reattached, or a replay starting over.
    def _unclaim(self, message: CastMessage) -> None:
        match message:
            case DecideResolved() | DecideWithdrawn():
                self._claims.pop((message.cast_id, message.request_id), None)
            case CastHello() | CastGoodbye() | GrimoireBegin():
                self._claims = {
                    key: holder
                    for key, holder in self._claims.items()
                    if key[0] != message.cast_id
                }

    def _accept(self, message: CastMessage) -> OSError | None:
        failure = self._journal(message)
        self._fan_out(message)
        self._say(kind=message.kind, cast_id=message.cast_id, action="applied")
        return failure

    # A disk that is full is the daemon's problem and not the cast's. The
    # journal is called from inside a socket read loop, so an OSError let out of
    # here ends that connection and tells the cast it disconnected — over
    # something the cast did nothing about and can do nothing about.
    def _journal(self, message: CastMessage) -> OSError | None:
        try:
            self._on_journal(message)
        except OSError as error:
            self._drop(message, reason=f"not journaled: {error}")
            return error
        return None

    # The same rule one layer over: a viewer that has gone is the daemon's
    # problem, and the cast writing when it went must not be the one that pays.
    # The dead surface is dropped rather than tried again on the next event —
    # its socket is not coming back, and the detach it never got to send is
    # exactly what this stands in for. Detached once every surface has the
    # message: a detach can release a claim, and no surface may hear that
    # release before the message it follows.
    def _fan_out(self, message: CastMessage) -> None:
        gone: list[Surface] = []
        for surface in list(self._surfaces):
            try:
                surface.send(message)
            except OSError as error:
                gone.append(surface)
                self._drop(message, reason=f"surface gone: {error}")
        for surface in gone:
            self.detach_surface(surface)

    def _drop(
        self, message: CastMessage | CastCancelRequested | CastSeen, *, reason: str
    ) -> None:
        self._say(
            kind=message.kind, cast_id=message.cast_id, action="dropped", reason=reason
        )

    def _say(
        self,
        *,
        kind: str,
        cast_id: str | None,
        action: Action,
        reason: str | None = None,
    ) -> None:
        self._on_routed(
            Routed(kind=kind, cast_id=cast_id, action=action, reason=reason)
        )

    # Derived, not recorded: each cast's own `CastHello` opens it, the rites
    # replay in the order they began, and every open prompt is asked again —
    # which is what a surface needs to paint the view the daemon is holding.
    def _replay(self) -> Iterator[WireMessage]:
        for view in self._casts.values():
            yield view.hello
            yield GrimoireBegin(cast_id=view.hello.cast_id)
            yield from _replay_rites(view)
            yield from _replay_prompts(view)
            yield from view.on_children.values()
            yield GrimoireEnd(cast_id=view.hello.cast_id)
            if view.status == "queued":
                yield CastQueued(cast_id=view.hello.cast_id)
            yield from _replay_goodbye(view)
            if view.blocked is not None:
                yield view.blocked


# `view`, not `cast`, throughout: the domain word collides with `typing.cast` in
# the repository's own debt metrics, and a view is what these actually hold.
# Returns why the message was refused, or None once it has been applied.
# Answered here rather than by a catch-all under the match: the reasons are true
# of these seven and of nothing else, and what is left over is what the match
# then has to cover for `assert_never` to hold.
def _refusal(view: CastView, message: CastUpdate) -> str | None:
    if isinstance(message, _ELSEWHERE):
        return _elsewhere(message)
    return _update(view, message)


def _update(view: CastView, message: _Viewed) -> str | None:
    refused: str | None = None
    match message:
        case GrimoireBegin():
            # The replay rule: what is cached for this cast is what the cast is
            # about to say again, so it goes before the replay rebuilds it.
            view.rites.clear()
            view.waiting.clear()
            view.on_children.clear()
        case GrimoireEnd():
            pass
        case CastQueued():
            view.status = "queued"
        case RiteStarted():
            view.rites[message.rite_id] = RiteView(started=message)
        case RiteDelta() | RiteFinished():
            refused = _update_rite(view, message)
        case (
            DecideRequested()
            | DecideResolved()
            | DecideWithdrawn()
            | DecideClaimed()
            | DecideReleased()
            | AwaitRequested()
            | AwaitEnded()
            | AwaitWithdrawn()
        ):
            refused = _update_wait(view, message)
        case CastGoodbye():
            _end(view, message)
        case TreeBlocked() | TreeFreed():
            refused = _update_tree(view, message)
        case _:
            assert_never(message)
    return refused


# A cast that is gone is not still asking, nor awaiting, nor inside a rite.
def _end(view: CastView, goodbye: CastGoodbye) -> None:
    view.status = goodbye.status
    view.ended = goodbye
    view.waiting.clear()
    view.on_children.clear()


# Said after the cast is gone, and nothing else about it changes.
def _update_tree(view: CastView, message: TreeBlocked | TreeFreed) -> str | None:
    match message:
        case TreeBlocked():
            view.blocked = message
        case _:
            if view.blocked is None or view.blocked.path != message.path:
                return _NOT_BLOCKED
            view.blocked = None
    return None


def _elsewhere(
    message: (
        LockAcquireRequested
        | LockGranted
        | LockDenied
        | LockReleased
        | CodingSlotRequested
        | CodingSlotGranted
        | CodingSlotReleased
        | EnqueueRequested
        | EnqueueAccepted
        | EnqueueRefused
    ),
) -> str:
    if isinstance(message, _SLOTS):
        return _SLOTS_ELSEWHERE
    if isinstance(message, _ENQUEUES):
        return _QUEUE_ELSEWHERE
    return _LOCKS_LATER


# What a cast is blocked on: a human's answer, or another cast.
def _update_wait(
    view: CastView,
    message: (
        DecideRequested
        | DecideResolved
        | DecideWithdrawn
        | DecideClaimed
        | DecideReleased
        | AwaitRequested
        | AwaitEnded
        | AwaitWithdrawn
    ),
) -> str | None:
    match message:
        case DecideRequested():
            view.waiting[message.request_id] = Prompt(request=message)
        case AwaitRequested():
            view.on_children[message.request_id] = message
        case DecideResolved() | DecideWithdrawn():
            if view.waiting.pop(message.request_id, None) is None:
                return _NO_PROMPT
        case DecideClaimed():
            return _hold(view, message.request_id, claim_id=message.claim_id)
        case DecideReleased():
            return _hold(view, message.request_id, claim_id=None)
        case _:
            if view.on_children.pop(message.request_id, None) is None:
                return _NO_AWAIT
    return None


def _update_rite(view: CastView, message: RiteDelta | RiteFinished) -> str | None:
    if (rite := view.rites.get(message.rite_id)) is None:
        return _NO_RITE
    if isinstance(message, RiteDelta):
        lines = message.delta.splitlines() or [""]
        rite.lines.extend((message.quiet, line) for line in lines)
    else:
        rite.finished = message
    return None


# Named with its type, because `itemgetter` on its own answers `Any`.
_said_quiet: Callable[[tuple[bool, str]], bool] = itemgetter(0)


def _replay_rites(view: CastView) -> Iterator[WireMessage]:
    for rite in view.rites.values():
        yield rite.started
        # A run of lines said the same way is one delta, so a terminal that
        # follows the replay is spared what it was spared live.
        for quiet, run in groupby(rite.lines, key=_said_quiet):
            yield RiteDelta(
                cast_id=view.hello.cast_id,
                rite_id=rite.started.rite_id,
                # Every line ends, so a run's blank last line is not lost.
                delta="".join(f"{line}\n" for _, line in run),
                quiet=quiet,
            )
        if rite.finished is not None:
            yield rite.finished


# A cast that ended before this surface arrived still shows, and shows how it
# ended — `vekna log` lists recent casts, and the daemon has not forgotten
# this one yet.
def _replay_goodbye(view: CastView) -> Iterator[CastGoodbye]:
    if view.ended is not None and view.status != "queued":
        yield view.ended


def _hold(view: CastView, request_id: str, *, claim_id: str | None) -> str | None:
    if (prompt := view.waiting.get(request_id)) is None:
        return _NO_PROMPT
    prompt.claim_id = claim_id
    return None


# A claim is said after the prompt it claims, so a late surface knows what is
# being answered before it hears who holds it.
def _replay_prompts(view: CastView) -> Iterator[WireMessage]:
    for prompt in view.waiting.values():
        yield prompt.request
        if prompt.claim_id is not None:
            yield DecideClaimed(
                cast_id=view.hello.cast_id,
                request_id=prompt.request.request_id,
                claim_id=prompt.claim_id,
            )


# A cast read back from the events its journal kept: the view it comes to, and
# why reading stopped early, if it did. A journal that ends in a frame cut
# mid-write is what a crash leaves, and what landed before the cut is what a
# reader came for, so the view is returned beside the error rather than lost to
# it. A log the disk refuses is reported the same way. No view is a journal with
# no event of the cast's own to read.
def replayed(
    cast_id: str, events: Iterable[WireMessage]
) -> tuple[CastView | None, str | None]:
    hub, cut = Hub(), None
    try:
        for event in events:
            if isinstance(event, CastMessage):
                hub.apply(event)
    except (OSError, ValueError) as error:
        cut = str(error)
    return hub.casts.get(cast_id), cut


# Every cast the records hold as ended, and the ids of those whose log is cut
# short: it stopped reading early or before the goodbye, or the record says part
# was never written.
def recalled(
    records: Iterable[RunRecord], events: Callable[[str], Iterable[WireMessage]]
) -> tuple[list[CastView], list[str]]:
    views: list[CastView] = []
    cut_ids: list[str] = []
    for record in records:
        # No end on the record: the daemon holds that cast. The record's ending
        # stands over the log's, which a gap can leave without one. It is marked
        # seen: the journal keeps no seen mark and the daemon marks only a cast
        # it holds, so an old failure left unseen could never be cleared.
        match record.status:
            case "ok" | "error" | "disconnected":
                ending = CastGoodbye(
                    cast_id=record.hello.cast_id,
                    status=record.status,
                    detail=record.detail,
                    result=record.result,
                    seen=True,
                )
            case _:
                continue
        cast_id = record.hello.cast_id
        view, cut = replayed(cast_id, events(cast_id))
        view = view or CastView(hello=record.hello)
        short = cut is not None or record.gapped or view.ended is None
        _end(view, ending)
        views.append(view)
        if short:
            cut_ids.append(cast_id)
    return views, cut_ids
