import asyncio
import contextlib
import importlib
import io
import itertools
import json
import os
import shlex
import sys
from collections.abc import AsyncGenerator, Collection, Iterable, Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import NamedTuple, TextIO
from uuid import uuid4

from pydantic import BaseModel, JsonValue, TypeAdapter, ValidationError

from vekna.wire import (
    NEEDS_TREE,
    SHORT_ID,
    CastHello,
    WireMessage,
    admission_refusal,
    config_layers,
    daemon_refusal,
    default_config_path,
    default_socket_path,
    explained,
    flag_of,
    idle_projects,
    parse_flags,
    project_of,
)

from ._links.daemon import DaemonLink, LinkQueue, TeeChannel, ThrottledFocus, to_wire
from ._links.follow import Follower
from ._links.loader import (
    load_rituals_module,
    load_rituals_source,
    read_config,
    read_configs,
)
from ._links.resume import read_run
from ._links.standalone import StandaloneRenderer, Tail
from ._links.turns import Turns
from ._links.unattended import UnattendedChannel
from ._mills.audit import Audited, Evidence, report, validated
from ._mills.defaults import Default, Defaults, said_only
from ._mills.dispatch import component_flags
from ._mills.engine import (
    CAST_QUEUE,
    CODING_FOCUS,
    Compendium,
    Grimoire,
    current_rite,
    prompt_runner,
    run_cast,
)
from ._mills.follow import Lineage
from ._mills.graph import check_exits, step_graph
from ._mills.ledger import Ledger
from ._pacts import (
    Channel,
    Done,
    FocusMissingError,
    NoComponents,
    RiteEvent,
    Ritual,
    RitualDefinitionError,
    RitualError,
    RitualSource,
    StringOutput,
    Tome,
)

_UNCHECKED = "[defaults] were not fully checked: the rituals did not all load"
_USAGE = (
    "usage: vekna cast <ritual> [--<component> value ...]\n"
    '       vekna cast --prompt "<text>"\n'
    "       vekna cast --continue <cast_id>\n"
    "       vekna cast --unattended <ritual> ...  (refuse every decide)\n"
    "       vekna cast --no-follow <ritual> ...  (leave the casts it queued)\n"
    "       vekna cast --queue <ritual> ...  (hand it to the daemon and return)\n"
)
_RESUME_FLAG = "--resume"
_UNATTENDED_FLAG = "--unattended"
# Runtime-only, like `--resume`: the daemon spawns a cast with it, and a cast
# with it has no terminal to ask on.
_WIRED_FLAG = "--wired"
# A cast typed by hand stays at its terminal for the casts it queued, until
# they end; this lets it go once its own steps have.
_NO_FOLLOW_FLAG = "--no-follow"
_LEADING_FLAGS = frozenset({_UNATTENDED_FLAG, _WIRED_FLAG, _NO_FOLLOW_FLAG})
_FOLLOWING = "following the casts this one queued — Ctrl-C leaves them running\n"
_LEFT = "left them running — `vekna` shows them\n"
_WAIT = "wait for one to end"
_NEEDS_TREE = "needs a worktree — the daemon queues it again for one\n"
_NO_RITUALS = (
    "no rituals found (create a rituals.py or a rituals/ package in this directory,"
    " or name a tome under [rituals] in the user config)"
)
_RITUALS_FILE = "rituals.py"
_RITUALS_PACKAGE = "rituals"
_HELP_FLAGS = frozenset({"-h", "--help"})
_PROMPT_FLAGS = frozenset({"-p", "--prompt"})
_PROMPT_NAME = "prompt"
_PROMPT_MEDIUM = "coding"
_LOAD_ERRORS = (RitualError, ValueError, ImportError, OSError)
# Validated rather than dumped: `model_dump()` hands back `dict[str, Any]`, and
# what the wire carries is JSON.
_COMPONENTS: TypeAdapter[dict[str, JsonValue]] = TypeAdapter(dict[str, JsonValue])
_RESULT: TypeAdapter[JsonValue] = TypeAdapter(JsonValue)
# The lexicon may not import a folio, so each one is loaded by name and asked
# to register what it offers.
_FOLIOS = ("vekna.folio.coding", "vekna.folio.coding_claude")


# Registration is an explicit call, not an import side effect: importing a
# folio twice must not mean registering twice, and tests need a seam that is
# not "delete the module from sys.modules".
# A folio that does not import is not the cast's failure until a medium needs
# it, so each one is kept as said, for the refusal that comes then: the module
# missing may be a dependency of the SDK or a module of the folio's own, and
# the medium's install hint can only guess.
def _load_folios() -> tuple[str, ...]:
    unloaded: list[str] = []
    for name in _FOLIOS:
        try:
            importlib.import_module(name).register()
        except ModuleNotFoundError as error:
            unloaded.append(f"{name} did not load: {error}")
    return tuple(unloaded)


# A directory counts only with an `__init__.py`, at every level: a `rituals/`
# holding anything else would otherwise shadow a parent's real rituals.py and
# offer nothing in its place.
def _is_package(directory: Path) -> bool:
    return (directory / "__init__.py").is_file()


class _Discovery(NamedTuple):
    source: Path | None
    # Walking past a `rituals/` that is not a package is right — one may sit
    # above a project that has its own source, and stopping there would shadow
    # it. Reporting "no rituals found (create a rituals.py or a rituals/
    # package)" while standing next to a directory called `rituals` is not: the
    # answer is one empty file, and nothing in that sentence says so. Only the
    # walk that came back empty has the right to say it, so it is recorded here
    # rather than re-derived by a second walk that could blame a directory a
    # loaded source has already answered for.
    near_miss: Path | None


# Not a precedence rule. Both spellings name the ritual source and neither says
# it is the one meant, so a half-finished move into rituals/ would keep casting
# the file it was moved out of — silently, which is the shape of bug this
# feature exists to remove.
def _find_rituals_source(start: Path) -> _Discovery:
    near_miss: Path | None = None
    for directory in (start, *start.parents):
        file = directory / _RITUALS_FILE
        package = directory / _RITUALS_PACKAGE
        found_file, found_package = file.is_file(), _is_package(package)
        if found_file and found_package:
            msg = (
                f"{file} and {package} both name the ritual source here"
                " — delete or rename one"
            )
            raise RitualDefinitionError(msg)
        if found_file:
            return _Discovery(file, None)
        if found_package:
            return _Discovery(package, None)
        if near_miss is None and package.is_dir():
            near_miss = package
    return _Discovery(None, near_miss)


def _no_rituals(near_miss: Path | None) -> str:
    if near_miss is None:
        return _NO_RITUALS
    return f"{_NO_RITUALS}\n({near_miss} is not one — every level needs an __init__.py)"


class _Library(NamedTuple):
    compendium: Compendium
    # What an empty compendium should say. The walk that discovered nothing is
    # the only place that knows whether there was a near miss, and it has been
    # left behind by the time anyone asks.
    when_empty: str
    # Each configured module that did not import. Its warning is already on
    # stderr; what `list` still owes it is the exit code.
    skipped: tuple[str, ...]
    defaults: Defaults


# A module is somebody else's package: one that is not installed here must not
# take the project's own rituals down with it. Its sweep is all or nothing, so
# skipping it leaves nothing half-shelved.
def _load_tomes(
    tomes: Iterable[Tome], *, root: Path
) -> tuple[list[tuple[str, RitualSource]], list[str]]:
    shelves: list[tuple[str, RitualSource]] = []
    skipped: list[str] = []
    for namespace, module in tomes:
        try:
            found = load_rituals_module(module, root=root)
        except RitualDefinitionError as error:
            skipped.append(str(error))
            continue
        shelves.extend((namespace, source) for source in found)
    for message in skipped:
        sys.stderr.write(f"warning: {message} — its rituals are skipped\n")
    return shelves, skipped


# `files` is additive, not a replacement for the source found by walking up:
# naming that same file is how an author is explicit about it, so a source
# already loaded is skipped rather than colliding with itself. Two *different*
# sources claiming one ritual name is still an error.
# The loader reaches the filesystem and so may not touch the compendium in
# _mills: it hands back what it found, and binding the two is this layer's job.
def _build_library(cwd: Path) -> _Library:
    shelves: list[tuple[str, RitualSource]] = []
    seen_files: set[Path] = set()
    # Ordered as well as unique: a tome's namespace is its own, so loading them
    # after every file reorders nothing that can collide.
    tomes: dict[Tome, None] = {}

    def load_source(path: Path) -> None:
        # Resolved so `..`, symlinks and a config-relative spelling of the
        # discovered source all collapse to one entry — a package reached twice
        # deduplicates here exactly as a file does.
        if (resolved := path.resolve()) in seen_files:
            return
        seen_files.add(resolved)
        shelves.extend(("", found) for found in load_rituals_source(resolved))

    discovered = _find_rituals_source(cwd)
    if discovered.source is not None:
        load_source(discovered.source)
    configs = read_configs(cwd)
    for layer, read in configs:
        rituals = read.rituals
        # Relative to the config file, not the cwd: a project .vekna.toml is
        # found by walking parents, and a global one is shared by every
        # directory — resolving against the cwd would mean a different file
        # each time.
        for relative in rituals.files:
            # The discovered source was found by looking, so it is there by
            # construction; a configured one is a line somebody typed, and the
            # bare `[Errno 2]` the loader would raise names the path it tried
            # without naming the file that asked for it.
            if not (named := layer.path.parent / relative).exists():
                msg = f"{layer.path}: [rituals] names {named}, which does not exist"
                raise RitualDefinitionError(msg)
            load_source(named)
        # Per name as well as module: a module the global config lists and a
        # project renames is reachable under both.
        tomes.update((tome, None) for tome in rituals.modules)
    from_tomes, skipped = _load_tomes(tomes, root=cwd)
    shelves.extend(from_tomes)
    # Every source loaded before any collision is reported, so one cast names
    # them all. A file that fails to import has already stopped the sweep:
    # against a half-loaded library the collisions would be invented.
    compendium = Compendium(shelves)
    # Every exit resolved before anything is cast: an annotation naming a class
    # no step takes is well-typed, so this check is the only thing that catches
    # it, and here it catches it on `list` and `show` as well as `cast`.
    for name in compendium.names():
        check_exits(compendium.ritual(name))
    # A near miss is only ever found when discovery came back empty, so
    # anything seen here was named by a config — and a config that loaded is
    # the answer to where the rituals were meant to come from.
    loaded = bool(seen_files or from_tomes)
    return _Library(
        compendium,
        _no_rituals(None if loaded else discovered.near_miss),
        tuple(skipped),
        Defaults(configs),
    )


def _component_options(ritual: Ritual) -> str:
    parts: list[str] = []
    for name, type_name, required in component_flags(ritual.components):
        flag = f"{flag_of(name)} <{type_name}>"
        parts.append(flag if required else f"[{flag}]")
    return "  " + " ".join(parts) if parts else ""


def _help_text(cwd: Path) -> str:
    lines = [
        _USAGE.rstrip(),
        "",
        (
            "Run a ritual defined in rituals.py or a rituals/ package"
            " (or configured via .vekna.toml or the user config)."
        ),
        "Each ritual's component fields are passed as --options.",
        "",
        '--prompt/-p "<text>" casts a one-step ritual on the coding medium',
        "instead, with no ritual source required.",
        "",
    ]
    try:
        library = _build_library(cwd)
    except _LOAD_ERRORS as error:
        lines.append(f"(could not load rituals: {error})")
        return "\n".join(lines) + "\n"
    compendium = library.compendium
    if not (names := compendium.names()):
        lines.append(library.when_empty)
        return "\n".join(lines) + "\n"
    lines.append("available rituals:")
    lines += [
        f"  {name}{_component_options(compendium.ritual(name))}" for name in names
    ]
    return "\n".join(lines) + "\n"


def _list_text(library: _Library) -> str:
    compendium = library.compendium
    if not (names := compendium.names()):
        return f"{library.when_empty}\n"
    return "".join(
        f"{name}{_component_options(compendium.ritual(name))}\n" for name in names
    )


def _shown(value: JsonValue) -> str:
    return value if isinstance(value, str) else json.dumps(value)


# A required field the config answers is no longer the operator's to type, so
# it prints the answer and where it came from rather than reading as owed.
def _component_lines(the_ritual: Ritual, defaults: Mapping[str, Default]) -> list[str]:
    if not (flags := component_flags(the_ritual.components)):
        return ["  (none)"]
    lines: list[str] = []
    for name, type_name, required in flags:
        flag = f"  {flag_of(name)} <{type_name}>"
        if (default := defaults.get(name)) is not None:
            lines.append(f"{flag}  = {_shown(default.value)} ({default.layer.source})")
        else:
            lines.append(flag + ("" if required else "  (optional)"))
    return lines


def _show_text(the_ritual: Ritual, defaults: Mapping[str, Default]) -> str:
    graph = step_graph(the_ritual)
    lines = [
        the_ritual.name,
        f"max steps: {the_ritual.max_steps}",
        *(["worktree: yes"] if the_ritual.worktree else []),
        "",
        "components:",
        *_component_lines(the_ritual, defaults),
        "",
        "steps:",
        *(f"  {label} → {', '.join(targets) or '?'}" for label, targets in graph),
    ]
    return "\n".join(lines) + "\n"


def _show(library: _Library, name: str) -> int:
    try:
        the_ritual = library.compendium.ritual(name)
        text = _show_text(the_ritual, library.defaults.of(the_ritual))
    except RitualDefinitionError as error:
        sys.stderr.write(f"{error}\n")
        return 2
    sys.stdout.write(text)
    return 0


def _library_or_usage() -> _Library | None:
    try:
        return _build_library(Path.cwd())
    except _LOAD_ERRORS as error:
        sys.stderr.write(f"{error}\n")
        return None


def rituals_list() -> int:
    if (library := _library_or_usage()) is None:
        return 2
    sys.stdout.write(_list_text(library))
    # The listing is all a check in CI has to go on, and a skipped module has
    # made it shorter without saying so on stdout.
    return 1 if library.skipped else 0


def rituals_show(name: str) -> int:
    if (library := _library_or_usage()) is None:
        return 2
    return _show(library, name)


# The rituals the library loads here, or None when it does not load whole: a
# `[defaults]` table is then checked against nothing. Every ritual's defaults
# are validated on the way, which `show` does for one. A skipped tome's warning
# is caught: it is an error of the report's, not a line above it.
def _audited_rituals(cwd: Path, errors: list[str]) -> Collection[str] | None:
    warned = io.StringIO()
    try:
        with contextlib.redirect_stderr(warned):
            library = _build_library(cwd)
    except _LOAD_ERRORS as error:
        errors += warned.getvalue().splitlines()
        errors.append(str(error))
        return None
    names = library.compendium.names()
    for name in names:
        try:
            library.defaults.of(library.compendium.ritual(name))
        except RitualDefinitionError as error:
            errors.append(str(error))
    errors += library.skipped
    return None if library.skipped else names


# `problems` and `machine` are the root's word on its own tables, `[circle]`
# and `[window]`, which the lexicon may not import the models of: what is
# wrong in them, and which keys of each only the user's top level may set.
# Every problem is collected rather than raised at the first. The root's
# readers and this one may name the same unreadable file: the report says it
# once.
def audit(problems: list[str], machine: Mapping[str, Collection[str]]) -> int:
    cwd = Path.cwd()
    layers, unread = config_layers(cwd)
    errors = [*unread, *problems]
    audited: list[Audited] = []
    for layer in layers:
        try:
            audited.append(Audited(layer, read_config(layer)))
        except RitualDefinitionError as error:
            audited.append(Audited(layer, None))
            errors.append(str(error))
    rituals = None
    if not unread and validated(audited):
        rituals = _audited_rituals(cwd, errors)
    if rituals is None:
        errors.append(_UNCHECKED)
    evidence = Evidence(
        layers=audited,
        user=default_config_path(),
        machine=machine,
        rituals=rituals,
        errors=errors,
        pointless=idle_projects(),
    )
    sys.stdout.write(report(evidence))
    return 1 if errors else 0


def _prompt_ritual(prompt: str) -> Ritual:
    run_prompt = prompt_runner(_PROMPT_MEDIUM)

    async def ask(_: BaseModel) -> Done[StringOutput]:
        return Done(await run_prompt(prompt))

    return Ritual(
        name=_PROMPT_NAME,
        components=NoComponents,
        run=ask,
        max_steps=1,
        exits=(),
        ends=True,
    )


def _prompt_text(argv: list[str]) -> str | None:
    first, *rest = argv
    flag, separator, inline = first.partition("=")
    if flag not in _PROMPT_FLAGS:
        return None
    text = inline if separator else " ".join(rest)
    if separator and rest:
        raise ValueError(_USAGE.rstrip())
    if not text:
        raise ValueError(_USAGE.rstrip())
    return text


class _Plan(NamedTuple):
    ritual: Ritual
    components: BaseModel
    unattended: bool
    # What `enqueue` resolves a ritual's name against.
    compendium: Compendium
    # What the interrupted cast already did, and which cast that was. Both None
    # for a cast that is starting rather than carrying one on.
    ledger: Ledger | None = None
    resumed_from: str | None = None
    # A queued record is the cast's first run, so it keeps the id the daemon
    # gave it rather than minting one that would leave the queued row open.
    cast_id: str | None = None
    # Spawned by the daemon: no terminal, so prompts are answered over the wire.
    wired: bool = False
    # Run somewhere other than the tree it was asked from, which only the tree
    # the daemon leased for it is: its first spawn is always where it was asked.
    leased: bool = False
    # The cast that queued this one, kept on the hello its own run says.
    enqueued_by: str | None = None
    # The vigil that started this one, kept the same way.
    vigil: str | None = None
    # Each folio that did not import, as `_load_folios` said it.
    unloaded: tuple[str, ...] = ()
    # Stay for the casts it queued once its own steps end.
    follow: bool = True


# Nobody typed a recorded cast's components, so a refusal names the cast and
# the model's fields, not flags.
def _recorded_components(
    *,
    cast_id: str,
    ritual: Ritual,
    recorded: Mapping[str, JsonValue],
    defaults: Mapping[str, Default] | None = None,
) -> BaseModel:
    unfit = f"cast {cast_id!r}: its recorded components do not fit {ritual.name}"
    fields = ritual.components.model_fields
    if unknown := [key for key in recorded if key not in fields]:
        msg = f"{unfit} — it takes no {', '.join(repr(key) for key in unknown)}"
        raise RitualDefinitionError(msg)
    values: dict[str, JsonValue] = {
        key: default.value for key, default in (defaults or {}).items()
    }
    values.update(recorded)
    try:
        return said_only(ritual.components.model_validate(values), recorded)
    except ValidationError as error:
        msg = f"{unfit} — {explained(error)}"
        raise RitualDefinitionError(msg) from error


def _resume(cast_id: str, *, unattended: bool) -> _Plan:
    resumption = read_run(cast_id)
    hello = resumption.record.hello
    # Unattended if either the record or the operator says so. Unattended once
    # stays so: a step that skipped a question must skip it again, or the record
    # stops lining up with the replay. Turning an attended cast unattended only
    # ends the replay at the first `decide` it now skips, which replay handles.
    refusing = unattended or hello.unattended
    library = _build_library(Path.cwd())
    compendium = library.compendium
    the_ritual = compendium.ritual(hello.ritual)
    if resumption.record.status == "queued":
        # Nobody typed a queued cast's components: whoever queued it named what
        # it meant, and this repo's defaults answer the rest. The cast is named
        # because nobody typed it either: it is a row in `vekna log`, not a
        # command line still on screen.
        return _Plan(
            the_ritual,
            _recorded_components(
                cast_id=cast_id,
                ritual=the_ritual,
                recorded=hello.components,
                defaults=library.defaults.of(the_ritual),
            ),
            refusing,
            cast_id=cast_id,
            leased=Path.cwd().resolve() != Path(hello.project_root).resolve(),
            compendium=compendium,
            enqueued_by=hello.enqueued_by,
            vigil=hello.vigil,
        )
    # The record holds the components as the CLI already validated them once,
    # so they are validated again against the same model rather than
    # re-derived into flags and parsed back out.
    components = _recorded_components(
        cast_id=cast_id, ritual=the_ritual, recorded=hello.components
    )
    if hello.said is not None:
        said_only(components, hello.said)
    # Not an error: a cast killed before its first rite landed has nothing to
    # replay. But every step it redoes is one the operator may have expected
    # off the record.
    if (ledger := Ledger.from_resumption(resumption)).empty:
        sys.stderr.write(
            f"note: cast {cast_id!r} recorded nothing to replay"
            " — every step runs live\n"
        )
    return _Plan(
        ritual=the_ritual,
        components=components,
        unattended=refusing,
        ledger=ledger,
        resumed_from=cast_id,
        compendium=compendium,
    )


def _resolve_cast(argv: list[str], *, unattended: bool) -> _Plan:
    if (prompt := _prompt_text(argv)) is not None:
        return _Plan(_prompt_ritual(prompt), NoComponents(), unattended, Compendium([]))
    name, *flags = argv
    # Both spellings, because `--prompt` takes both: `--resume=c1` otherwise
    # reached the compendium and came back as "no ritual named '--resume=c1'",
    # which names everything except what was actually wrong.
    flag, separator, inline = name.partition("=")
    if flag == _RESUME_FLAG:
        wanted = [inline] if separator else flags
        if not wanted or not wanted[0]:
            raise ValueError(_USAGE.rstrip())
        return _resume(wanted[0], unattended=unattended)
    return _checked(name, flags, unattended=unattended)


def _checked(name: str, flags: list[str], *, unattended: bool) -> _Plan:
    library = _build_library(Path.cwd())
    the_ritual = library.compendium.ritual(name)
    return _Plan(
        the_ritual,
        library.defaults.components(the_ritual, parse_flags(flags)),
        unattended,
        compendium=library.compendium,
    )


# Whether the daemon can be asked for this cast, said here because the daemon
# loads no ritual: a name or a component that is wrong would otherwise be a
# failed cast found later in `vekna log`.
def queueable(argv: list[str]) -> int:
    name, *flags = argv
    try:
        _checked(name, flags, unattended=False)
    except _LOAD_ERRORS as error:
        sys.stderr.write(f"{error}\n")
        return 2
    return 0


# A cast returns a model or nothing, so its result renders as JSON rather than
# as whatever repr the model happens to carry.
def _rendered(result: BaseModel | None) -> str:
    return "null" if result is None else result.model_dump_json()


async def _hello(*, cast_id: str, plan: _Plan) -> CastHello:
    return CastHello(
        cast_id=cast_id,
        project_root=str(Path.cwd()),
        project=await project_of(Path.cwd()),
        ritual=plan.ritual.name,
        components=_COMPONENTS.validate_json(plan.components.model_dump_json()),
        said=sorted(plan.components.model_fields_set),
        started_at=datetime.now(tz=UTC),
        resumed_from=plan.resumed_from,
        wired=plan.wired,
        unattended=plan.unattended,
        enqueued_by=plan.enqueued_by,
        vigil=plan.vigil,
        pid=os.getpid(),
    )


# What a daemon arriving mid-cast has to be told: everything the grimoire has
# recorded, and any prompt already on screen, which is not in it.
def _backlog(
    *, cast_id: str, grimoire: Grimoire, channel: TeeChannel
) -> list[WireMessage]:
    replayed: list[WireMessage] = [
        to_wire(event, cast_id=cast_id) for event in grimoire.events
    ]
    return replayed + channel.open_prompts()


# Every agent session this cast opens counts against the daemon's coding limit.
# A cast with no coding focus is left to fail at the call that needs one, not
# refused here for work it may never do.
def _throttled(link: DaemonLink) -> contextlib.AbstractContextManager[None]:
    try:
        inner = CODING_FOCUS.resolve()
    except FocusMissingError:
        return contextlib.nullcontext()
    return CODING_FOCUS.scope(ThrottledFocus(inner=inner, link=link))


# The one terminal a typed cast and the casts it set going share. The turns say
# the typed cast's own lines, under its name once another cast has spoken. The
# asker asks every question, the followed casts' too: they share one stdin, and
# a question is the asking cast's by its prompt, not by a line above it.
class _Terminal(NamedTuple):
    turns: Turns
    asker: StandaloneRenderer


# Every way a cast can end goes through one notify: an `except` per error type
# would leave whatever it does not name — the AttributeError a step raises —
# silent, which is the walked-away-from-the-terminal case the notification
# exists for. `detail` outlives its block; `error` does not.
async def _cast(
    *,
    plan: _Plan,
    grimoire: Grimoire,
    channel: Channel,
    link: DaemonLink,
    terminal: _Terminal,
) -> int:
    try:
        with _throttled(link):
            result = await link.cancellable(
                run_cast(
                    ritual=plan.ritual,
                    components=plan.components,
                    grimoire=grimoire,
                    channel=channel,
                    ledger=plan.ledger,
                )
            )
    except FocusMissingError as error:
        detail = "; ".join((str(error), *plan.unloaded))
        sys.stderr.write(f"{detail}\n")
        code = 2
    except RitualError as error:
        sys.stderr.write(f"cast failed: {error}\n")
        code, detail = 1, str(error)
    except Exception as error:
        # A rituals.py under development dies here, and its traceback is the
        # whole diagnosis — say it to the desktop, then let it out unchanged.
        terminal.asker.notify("failed", f"{plan.ritual.name}: {error}")
        raise
    else:
        await link.close(
            status="ok",
            result=(
                None
                if result is None
                else _RESULT.validate_json(result.model_dump_json())
            ),
        )
        terminal.asker.notify("done", plan.ritual.name)
        terminal.turns.renderer.say(f"result: {_rendered(result)}\n")
        return 0
    await link.close(status="error", detail=detail)
    terminal.asker.notify("failed", f"{plan.ritual.name}: {detail}")
    return code


# A step's print goes through the tail, or its line would count as still the
# terminal's last and go back over what was printed. stderr joins only when both
# streams reach a terminal: piped, no line goes back, and they stay apart.
# shortcut: a child process inheriting the terminal writes past the tail, so its
# last line can still go. Upgrade if a ritual runs one outside the shell medium.
async def _run(plan: _Plan) -> int:
    # Unique per cast, not per ritual, and a resumed cast is a new one: cast_id
    # is the wire's correlation key, and which cast this one carries on from is
    # a field of its own on the hello.
    cast_id = plan.cast_id if plan.cast_id is not None else uuid4().hex
    hello = await _hello(cast_id=cast_id, plan=plan)
    screen = Tail(sys.stdout)
    turns = Turns(screen, typed=f"{hello.ritual} {cast_id[:SHORT_ID]}")
    out = turns.typed
    terminal = _Terminal(turns=turns, asker=StandaloneRenderer(out=screen))
    err: TextIO = sys.stderr
    with (
        contextlib.redirect_stdout(out),
        contextlib.redirect_stderr(out if out.isatty() and err.isatty() else err),
    ):
        return await _run_on(plan, terminal, hello=hello)


# The renderer and the wire both, in that order: what the operator sees does not
# wait on a socket, and a cast with no daemon behaves exactly as it did.
async def _run_on(plan: _Plan, terminal: _Terminal, *, hello: CastHello) -> int:
    cast_id = hello.cast_id
    link = DaemonLink(socket_path=default_socket_path(), hello=hello)
    tee = TeeChannel(
        inner=None if plan.wired else terminal.asker,
        link=link,
        cast_id=cast_id,
        rite_id=lambda: current_rite().parent_id,
    )
    channel: Channel = UnattendedChannel() if plan.unattended else tee

    def emit(event: RiteEvent) -> None:
        terminal.turns.renderer.render(event)
        link.send(to_wire(event, cast_id=cast_id))

    grimoire = Grimoire(on_event=emit)

    # The same backlog either way: at the start it is empty, and a daemon that
    # turns up later gets whatever has happened by then. One path, so the
    # mid-cast attach is not a road only a rare timing takes.
    def backlog() -> list[WireMessage]:
        return _backlog(cast_id=cast_id, grimoire=grimoire, channel=tee)

    await link.attach(backlog=backlog)
    watcher = asyncio.create_task(link.keep_attached(backlog))
    lineage = Lineage(cast_id)
    async with _follower(
        plan=plan, link=link, lineage=lineage, terminal=terminal
    ) as follower:
        try:
            # The queue the cast's `enqueue` and `await_cast` reach.
            with CAST_QUEUE.scope(
                LinkQueue(
                    link=link, ritual=plan.compendium.ritual, queued=lineage.expect
                )
            ):
                code = await _cast(
                    plan=plan,
                    grimoire=grimoire,
                    channel=channel,
                    link=link,
                    terminal=terminal,
                )
        finally:
            watcher.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await watcher
        if follower is None:
            return code
        return await _followed(
            code, follower=follower, lineage=lineage, renderer=terminal.turns.renderer
        )


# Only a cast typed by hand with a daemon to hear from follows: a spawned one has
# no terminal, and with no daemon it can have queued nothing.
@contextlib.asynccontextmanager
async def _follower(
    *, plan: _Plan, link: DaemonLink, lineage: Lineage, terminal: _Terminal
) -> AsyncGenerator[Follower | None]:
    if plan.wired or not plan.follow or not link.attached:
        yield None
        return
    follower = Follower(
        socket_path=default_socket_path(),
        lineage=lineage,
        display=terminal.turns,
        ask=None if plan.unattended else terminal.asker,
    )
    if not await follower.attach():
        yield None
        return
    try:
        yield follower
    finally:
        await follower.close()


# The worst of how this cast and the ones it queued ended. Ctrl-C while
# following leaves them running and keeps this cast's own code: they are the
# daemon's now, and nothing about them has gone wrong.
async def _followed(
    code: int, *, follower: Follower, lineage: Lineage, renderer: StandaloneRenderer
) -> int:
    if not lineage.settled:
        renderer.say(_FOLLOWING)
    try:
        settled = await follower.until_settled()
    except asyncio.CancelledError:
        renderer.say(_LEFT)
        return code
    if code:
        return code
    if not settled:
        sys.stderr.write(follower.lost)
        return 1
    return 1 if lineage.failed else 0


# Only a queued first run asks: a cast typed by hand runs where it was typed, and
# a resumed one carries on in the tree its interrupted run left.
def _needs_tree(plan: _Plan) -> bool:
    return (
        plan.wired
        and plan.cast_id is not None
        and plan.ritual.worktree
        and not plan.leased
    )


async def _drive(argv: list[str]) -> int:
    # Leading only, as the outer command hands them: past the ritual's name a
    # flag is a component's.
    leading = list(itertools.takewhile(_LEADING_FLAGS.__contains__, argv))
    argv = argv[len(leading) :]
    unattended = _UNATTENDED_FLAG in leading
    if argv and argv[0] in _HELP_FLAGS:
        sys.stdout.write(_help_text(Path.cwd()))
        return 0
    if not argv:
        sys.stderr.write(_USAGE)
        return 2
    unloaded = _load_folios()
    try:
        plan = _resolve_cast(argv, unattended=unattended)._replace(
            wired=_WIRED_FLAG in leading,
            follow=_NO_FOLLOW_FLAG not in leading,
            unloaded=unloaded,
        )
    except _LOAD_ERRORS as error:
        sys.stderr.write(f"{error}\n")
        return 2
    if _needs_tree(plan):
        sys.stderr.write(_NEEDS_TREE)
        return NEEDS_TREE
    return await _begin(plan, argv)


# Both asked before any step runs: the link would only stay away from a daemon
# of another version, and a cast nobody can see is not what was asked for.
async def _begin(plan: _Plan, argv: list[str]) -> int:
    if (refusal := await daemon_refusal(default_socket_path())) is not None:
        sys.stderr.write(f"{refusal}\n")
        return 2
    if (full := await _full(plan, argv)) is not None:
        sys.stderr.write(f"{full}\n")
        return 1
    return await _run(plan)


# A cast the daemon spawned was given its slot before it began. One typed by
# hand asks. Only a named ritual run attended can be queued as typed: a resumed
# cast has no flags to queue again with, an unattended one would come back
# attended, and `--queue` takes no prompt.
async def _full(plan: _Plan, argv: list[str]) -> str | None:
    if plan.wired:
        return None
    reason = await admission_refusal(default_socket_path(), str(Path.cwd()))
    if reason is None:
        return None
    if (
        plan.resumed_from is not None
        or plan.unattended
        or _prompt_text(argv) is not None
    ):
        return f"{reason}: {_WAIT}"
    queue = f"vekna cast --queue {shlex.join(argv)}"
    return f"{reason}: queue it with `{queue}`, or {_WAIT}"


def main(argv: list[str]) -> int:
    return asyncio.run(_drive(argv))
