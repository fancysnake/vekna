from datetime import timedelta
from pathlib import Path

import pytest

from vekna.links.window_config import (
    HISTORY_AFTER,
    history_after,
    saved_bookmarks,
    window_problems,
)
from vekna.pacts.casts import Saved


@pytest.fixture(name="config")
def _config(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    (tmp_path / "config" / "vekna").mkdir(parents=True)
    return tmp_path / "config" / "vekna" / "config.toml"


def _project(tmp_path: Path, toml: str) -> Path:
    project = tmp_path / "proj"
    project.mkdir()
    (project / ".vekna.toml").write_text(toml, encoding="utf-8")
    return project


class TestHistoryAfter:
    @staticmethod
    def test_nothing_configured_is_the_default(tmp_path: Path, config: Path):
        assert not config.exists()
        assert history_after(tmp_path) == (HISTORY_AFTER, "")

    @staticmethod
    def test_the_project_s_duration_wins_over_the_user_s(tmp_path: Path, config: Path):
        config.write_text('[window]\nhistory_after = "P2D"\n', encoding="utf-8")
        project = _project(tmp_path, '[window]\nhistory_after = "PT30M"\n')

        assert history_after(project) == (timedelta(minutes=30), "")

    @staticmethod
    def test_a_project_that_does_not_say_leaves_it_to_the_user(
        tmp_path: Path, config: Path
    ):
        config.write_text('[window]\nhistory_after = "PT0S"\n', encoding="utf-8")
        project = _project(tmp_path, "[circle]\nprocesses = 2\n")

        assert history_after(project) == (timedelta(0), "")

    @staticmethod
    @pytest.mark.parametrize("value", ['"soon"', '"-P1D"'])
    def test_a_duration_that_will_not_read_is_named_and_passed_over(
        tmp_path: Path, config: Path, value: str
    ):
        config.write_text('[window]\nhistory_after = "P2D"\n', encoding="utf-8")
        project = _project(tmp_path, f"[window]\nhistory_after = {value}\n")

        after, ignored = history_after(project)

        assert after == timedelta(days=2)
        assert ignored.startswith(f"{project / '.vekna.toml'}: ")
        assert "history_after" in ignored
        assert ignored.endswith(" — [window] ignored")


def _checkout(tmp_path: Path, name: str) -> Path:
    checkout = tmp_path / name
    (checkout / ".git").mkdir(parents=True)
    return checkout


def _projects(tmp_path: Path, *names: str) -> str:
    return "".join(
        f'[projects.{name}]\npath = "{_checkout(tmp_path, name)}"\n' for name in names
    )


class TestSavedBookmarks:
    @staticmethod
    def test_nothing_configured_saves_none(config: Path):
        assert not config.exists()
        assert saved_bookmarks() == ((), "")

    @staticmethod
    def test_a_bookmark_holds_the_repository_of_each_project_it_names(
        tmp_path: Path, config: Path
    ):
        config.write_text(
            _projects(tmp_path, "app", "api") + '[[window.bookmarks]]\nname = "heals"\n'
            'projects = ["app", "api"]\nrituals = ["heal.pr"]\n'
            '[[window.bookmarks]]\nname = "app"\nprojects = ["app"]\n',
            encoding="utf-8"
        )

        saved, left_out = saved_bookmarks()

        app, api = (str(tmp_path / name / ".git") for name in ("app", "api"))
        assert saved == (
            Saved(
                name="heals",
                projects=frozenset({app, api}),
                rituals=frozenset({"heal.pr"}),
            ),
            Saved(name="app", projects=frozenset({app})),
        )
        assert not left_out

    @staticmethod
    def test_a_bookmark_that_cannot_be_shown_is_named_and_the_others_stay(
        tmp_path: Path, config: Path
    ):
        config.write_text(
            _projects(tmp_path, "app")
            + '[[window.bookmarks]]\nname = "typo"\nprojects = ["app", "ap"]\n'
            '[[window.bookmarks]]\nname = "empty"\n'
            '[[window.bookmarks]]\nname = "naps"\nrituals = ["nap"]\n'
            '[[window.bookmarks]]\nname = "naps"\nrituals = ["sleep"]\n',
            encoding="utf-8"
        )

        saved, left_out = saved_bookmarks()

        source = f"{config}: [[window.bookmarks]]"
        assert saved == (Saved(name="naps", rituals=frozenset({"nap"})),)
        assert left_out == (
            f"{source} 'typo' names ap, which [projects] does not have"
            " — bookmark ignored"
            f" · {source} 'empty' names no projects and no rituals — bookmark ignored"
            f" · {source} 'naps' has the name of the one before it — bookmark ignored"
        )
        assert window_problems(tmp_path) == left_out.split(" · ")

    @staticmethod
    def test_a_project_s_own_file_saves_no_bookmark(tmp_path: Path, config: Path):
        assert not config.exists()
        project = _project(
            tmp_path, '[[window.bookmarks]]\nname = "naps"\nrituals = ["nap"]\n'
        )

        assert saved_bookmarks() == ((), "")
        assert history_after(project) == (HISTORY_AFTER, "")

    @staticmethod
    def test_a_window_table_that_will_not_read_saves_none(config: Path):
        config.write_text(
            '[[window.bookmarks]]\nname = "naps"\nritual = ["nap"]\n', encoding="utf-8"
        )

        assert saved_bookmarks() == ((), "")
        problem = (
            f"{config}: window.bookmarks.0.ritual: Extra inputs are not permitted"
            " — [window] ignored"
        )
        assert window_problems(config.parent) == [problem]
