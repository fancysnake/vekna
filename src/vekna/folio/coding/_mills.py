from collections.abc import Sequence
from dataclasses import dataclass
from typing import TypeVar, overload

from pydantic import JsonValue, TypeAdapter, ValidationError

from vekna.lexicon import (
    CODING_FOCUS,
    AskFn,
    Channel,
    CodingCall,
    FocusReply,
    GateFn,
    Question,
    RiteContext,
    RitualError,
    StringOutput,
    current_rite,
    emit_delta,
    medium,
    record_result,
    replayed,
)

from ._pacts import (
    ApprovalRejectedError,
    CodingOpts,
    CodingOutputError,
    CodingRecord,
    CodingResult,
    CodingSessionError,
    Session,
)

_OutputT = TypeVar("_OutputT")

APPROVE = "approve"
REJECT = "reject"

MEDIUM = "coding"
INSTALL_HINT = "the Claude Focus needs claude-agent-sdk: pip install claude-agent-sdk"

# `model_dump()` hands back `dict[str, Any]`; this is what says the journal only
# ever holds JSON, in the one place that puts something in it.
_JOURNALLED: TypeAdapter[dict[str, JsonValue]] = TypeAdapter(dict[str, JsonValue])


def _make_gate(channel: Channel, gate_tools: Sequence[str] | None) -> GateFn | None:
    if gate_tools is None:
        return None
    watched = frozenset(gate_tools)

    async def gate(tool: str) -> bool:
        if tool not in watched:
            return True
        answer = await channel.decide(Question(prompt=f"allow tool {tool!r}?"))
        return answer == "yes"

    return gate


def _make_ask(channel: Channel) -> AskFn:
    # The agent asks; the human answers on whichever surface is attached. The
    # agent's options are guesses at what the human will say, so they are always
    # offered as suggestions rather than as the only answers allowed.
    async def ask(question: str, options: Sequence[str] | None) -> str:
        offered = None if options is None else tuple(options)
        return await channel.decide(
            Question(prompt=question, options=offered, free=True)
        )

    return ask


# What the rest of the call needs off a declaration: which session to resume,
# and which key to file the reply under. A key is the thread's identity and
# outlives the call; `resume` is what this one call carries in.
@dataclass(frozen=True)
class _Thread:
    declared: Session
    resume: str | None
    key: str | None


# Both checks take `object` rather than the parameter's own type, and that is
# what lets them exist: whether an author's `rituals.py` is type-checked is up
# to them, so the runtime is the only place `session=None` or `key=3` is caught
# in general — and mypy, reading the annotation, would call a guard against an
# already-narrowed type unreachable.
def _declared(session: Session) -> Session:
    # Compared rather than looked up with `Session(...)`, which takes a `str`
    # and so would not see the arguments this check is here for.
    for word in Session:
        if session == word:
            return word
    wanted = f"{Session.NEW.value!r} or {Session.CONTINUE.value!r}"
    msg = f"session takes {wanted} — not {session!r}"
    raise CodingSessionError(msg)


def _keyed(key: str | None) -> str | None:
    if key is None:
        return None
    # Stripping once, here, is what makes it one classification: an unnamed
    # thread is a typo that would otherwise work — `key=""` opens a thread
    # under the empty string and reads as a fresh session forever — and
    # `" repair"` is the same typo wearing the name of a real thread it would
    # never join.
    if isinstance(key, str) and (stripped := key.strip()):
        return stripped
    msg = f"key names the thread this call is on — not {key!r}"
    raise CodingSessionError(msg)


# `new` starts fresh whether or not the call is keyed: a key says which thread
# the reply is filed under, and `new` deliberately restarts that thread.
# Unkeyed `continue` is the last session *any* coding rite produced, not the
# last `continue` call: a retry that wants the agent to remember what it already
# tried follows a first attempt written as a plain `coding(...)`, which under
# the default records no key of its own. Reading only its own kind would start
# that retry fresh while looking like it resumed — the failure the declaration
# exists to make visible.
def _thread(*, context: RiteContext, session: Session, key: str | None) -> _Thread:
    declared = _declared(session)
    keyed = _keyed(key)
    if declared == Session.NEW:
        return _Thread(declared=declared, resume=None, key=keyed)
    book = context.sessions
    resume = book.named(keyed) if keyed is not None else book.latest
    return _Thread(declared=declared, resume=resume, key=keyed)


# A reply with no id cannot be filed, and a call that declared a thread has to
# hear about it: the next call on that thread would otherwise resume whatever
# ran before this one while the ritual reads as threaded. Said out loud rather
# than raised — the agent's work is done and valid, and a Focus that reports no
# ids would otherwise be unusable with threads at all. A call that declared
# nothing stays quiet, having claimed nothing to lose.
def _record(*, context: RiteContext, thread: _Thread, session_id: str | None) -> None:
    if session_id is not None:
        context.sessions.record(session_id, name=thread.key)
        return
    if thread.declared == Session.NEW and thread.key is None:
        return
    label = f"key {thread.key!r}" if thread.key is not None else "the running session"
    emit_delta(f"the focus reported no session id: nothing recorded for {label}")


# What a coding rite is worth keeping: the reply itself, and the declaration
# that produced it. The text is here because a resumed cast rebuilds its return
# value out of this and nothing else — the same reply, not a second call.
# Written through the same model `_recorded` reads it back through, so the two
# halves of the round trip cannot come to hold different field lists.
def _telemetry(*, thread: _Thread, reply: FocusReply) -> dict[str, JsonValue]:
    record = CodingRecord(
        session=thread.declared.value,
        key=thread.key,
        session_id=reply.session_id,
        num_turns=reply.num_turns,
        cost_usd=reply.cost_usd,
        text=reply.text,
    )
    return _JOURNALLED.validate_json(record.model_dump_json())


def _recorded(prior: JsonValue) -> FocusReply:
    try:
        record = CodingRecord.model_validate(prior)
    except ValidationError as error:
        msg = f"a coding rite was journaled as something else: {error}"
        raise CodingOutputError(msg) from error
    return FocusReply(
        text=record.text,
        session_id=record.session_id,
        num_turns=record.num_turns,
        cost_usd=record.cost_usd,
    )


def _validate_output(*, output: type[_OutputT], text: str) -> _OutputT:
    adapter: TypeAdapter[_OutputT] = TypeAdapter(output)
    try:
        return adapter.validate_json(text)
    except ValueError as error:
        msg = f"agent output does not validate as {output!r}: {error}"
        raise CodingOutputError(msg) from error


@overload
async def coding(
    prompt: str,
    *,
    opts: CodingOpts | None = None,
    session: Session = Session.NEW,
    key: str | None = None,
) -> CodingResult: ...


@overload
async def coding(
    prompt: str,
    *,
    output: type[_OutputT],
    opts: CodingOpts | None = None,
    session: Session = Session.NEW,
    key: str | None = None,
) -> _OutputT: ...


@medium
async def coding(
    prompt: str,
    *,
    output: type[_OutputT] | None = None,
    opts: CodingOpts | None = None,
    session: Session = Session.NEW,
    key: str | None = None,
) -> CodingResult | _OutputT:
    context = current_rite()
    resolved = opts if opts is not None else CodingOpts()
    thread = _thread(context=context, session=session, key=key)
    schema: dict[str, JsonValue] | None = None
    if output is not None:
        schema = TypeAdapter(output).json_schema()
    call = CodingCall(
        prompt=prompt,
        model=resolved.model,
        system=resolved.system,
        cwd=resolved.cwd,
        output_schema=schema,
        focus_options=resolved.focus_options,
        resume=thread.resume,
    )
    # A rite this cast already ran before it was interrupted: the agent is not
    # called again, and the session it opened is filed as if it had been, so a
    # later call on that thread carries on where this one left off.
    # The focus is resolved on that branch and not before it, or a cast being
    # resumed on a machine with no agent SDK would be refused for work it had
    # already done.
    if (prior := replayed()) is not None:
        reply = _recorded(prior)
    else:
        focus = CODING_FOCUS.resolve()
        reply = await focus.run(
            call,
            on_delta=emit_delta,
            gate=_make_gate(context.channel, resolved.gate_tools),
            ask=_make_ask(context.channel),
        )
    _record(context=context, thread=thread, session_id=reply.session_id)
    # The declaration, not just the id: whether the author meant this rite to
    # carry context is the thing the journal cannot read off `session_id`.
    record_result(_telemetry(thread=thread, reply=reply))
    if output is None:
        return CodingResult(
            text=reply.text,
            session_id=reply.session_id,
            num_turns=reply.num_turns,
            cost_usd=reply.cost_usd,
        )
    return _validate_output(output=output, text=reply.text)


# The operator's word on one proposal, journaled so a resumed cast does not ask
# again. Folios may not import each other, so this asks the channel itself and
# not through `decide`.
@medium
async def approval(proposal: str) -> str:
    if (prior := replayed()) is None:
        answer = await current_rite().channel.decide(
            Question(prompt=proposal, options=(APPROVE, REJECT), free=True)
        )
    elif isinstance(prior, str):
        answer = prior
    else:
        msg = f"the journaled answer {prior!r} is not text"
        raise RitualError(msg)
    record_result(answer)
    return answer


# `approve` and `reject` are options of the question, so the agent never reads
# a reply to judge whether it approved; any other reply goes back to it as
# feedback. Each round is a `coding` rite and an `approval` rite. Every round
# after the first resumes by `key`, so it is required.
async def approved(
    prompt: str,
    *,
    key: str,
    opts: CodingOpts | None = None,
    session: Session = Session.NEW,
) -> CodingResult:
    proposal = await coding(prompt, opts=opts, session=session, key=key)
    said = await approval(proposal.text)
    if said == APPROVE:
        return proposal
    if said == REJECT:
        msg = f"the operator rejected what thread {key!r} proposed"
        raise ApprovalRejectedError(msg)
    # Feedback answers this proposal. Without an id the resumed call would land
    # on a session that never saw it, or on an older one filed under the name.
    if proposal.session_id is None:
        msg = (
            f"the focus reported no session id for what thread {key!r} proposed: "
            "feedback cannot be sent to the session that wrote it"
        )
        raise CodingSessionError(msg)
    return await approved(said, key=key, opts=opts, session=Session.CONTINUE)


# `vekna cast --prompt` reaches the medium through this, so the lexicon needs
# no import of its own — and no structural type for the result.
async def one_shot(prompt: str) -> StringOutput:
    return StringOutput(output=(await coding(prompt)).text)
