import importlib.metadata
from pathlib import Path
from unittest.mock import MagicMock, patch

from errbot.utils import entry_point_plugins, find_roots
from git import Actor, Repo

pytest_plugins = ["errbot.backends.test"]


def _init_sample_repo(base_dir: Path, name: str = "demo", branches: tuple[str, ...] = ("main", "dev")) -> Path:
    """Create a local git repository with an initial commit and requested branches."""
    repo_dir = base_dir / "org" / f"{name}.git"
    repo_dir.mkdir(parents=True, exist_ok=True)
    repo = Repo.init(repo_dir, initial_branch=branches[0])
    author = Actor("Test Author", "test@example.com")

    readme = repo_dir / "README.md"
    readme.write_text("initial\n", encoding="utf-8")
    repo.index.add(["README.md"])
    repo.index.commit("Initial commit", author=author, committer=author)

    for branch in branches[1:]:
        head = repo.create_head(branch)
        head.checkout()
        branch_file = repo_dir / f"{branch}.txt"
        branch_file.write_text(f"{branch}\n", encoding="utf-8")
        repo.index.add([f"{branch}.txt"])
        repo.index.commit(f"Add {branch} file", author=author, committer=author)

    repo.heads[branches[0]].checkout()
    return repo_dir


def _add_commit(repo_dir: Path, branch: str, filename: str, message: str) -> str:
    """Add a commit to a branch in an existing local git repository and return its hexsha."""
    repo = Repo(repo_dir)
    repo.heads[branch].checkout()
    author = Actor("Jane Doe", "jane@example.com")
    target = repo_dir / filename
    target.write_text(f"{message}\n", encoding="utf-8")
    repo.index.add([filename])
    commit = repo.index.commit(message, author=author, committer=author)
    return commit.hexsha


class TestPackaging:
    def test_entry_point_registered(self):
        eps = importlib.metadata.entry_points(group="errbot.plugins")
        names = [ep.name for ep in eps]
        assert "gitbot" in names

        ep = next(ep for ep in eps if ep.name == "gitbot")
        plugin_cls = ep.load()
        assert plugin_cls.__name__ == "GitBot"

    def test_entry_point_discovers_plug_file(self):
        paths = entry_point_plugins("errbot.plugins")
        plug_files = [Path(p) / "gitbot.plug" for p in paths if (Path(p) / "gitbot.plug").exists()]
        assert plug_files, "Expected gitbot.plug to be discoverable via errbot.plugins entry point"

    def test_repo_root_discovers_plug_file(self):
        repo_root = Path(__file__).resolve().parent.parent
        roots = find_roots(str(repo_root))
        expected = str(repo_root / "src" / "gitbot")
        assert expected in roots


class TestGitBotCommands:
    def _plugin(self, testbot):
        return testbot.bot.plugin_manager.plugins["GitBot"]

    def test_plugin_loads_and_shows_in_status(self, testbot):
        testbot.push_message("!status plugins")
        assert "GitBot" in testbot.pop_message()

    def test_git_following_when_empty(self, testbot):
        testbot.push_message("!git following")
        assert "You have no entry" in testbot.pop_message()

    def test_git_follow_requires_parameter(self, testbot):
        testbot.push_message("!git follow")
        assert "You need at least a parameter" in testbot.pop_message()

    def test_git_unfollow_requires_parameter(self, testbot):
        testbot.push_message("!git unfollow")
        assert "You need a parameter" in testbot.pop_message()

    def test_git_unfollow_unknown_repo(self, testbot):
        testbot.push_message("!git unfollow org/missing")
        assert "I cannot find org/missing repos" in testbot.pop_message()

    def test_follow_all_branches_and_unfollow(self, testbot, tmp_path):
        repo_dir = _init_sample_repo(tmp_path)
        plugin = self._plugin(testbot)

        testbot.push_message(f"!git follow {repo_dir}")
        response = testbot.pop_message()
        assert "org/demo" in response
        assert "main" in response
        assert "dev" in response
        assert Path(plugin.human_to_path("org/demo")).is_dir()

        testbot.push_message("!git following")
        following = testbot.pop_message()
        assert "org/demo" in following
        assert "main" in following
        assert "dev" in following

        testbot.push_message("!git unfollow org/demo dev")
        unfollow_branch = testbot.pop_message()
        assert "Heads dev have been removed from org/demo" in unfollow_branch
        assert "main" in unfollow_branch
        assert [h for h, _ in plugin["org/demo"]] == ["main"]
        assert Path(plugin.human_to_path("org/demo")).is_dir()

        testbot.push_message("!git unfollow org/demo")
        unfollow_repo = testbot.pop_message()
        assert "org/demo has been removed." in unfollow_repo
        assert "You have no entry" in unfollow_repo
        assert "org/demo" not in plugin
        assert not Path(plugin.human_to_path("org/demo")).exists()

    def test_follow_specific_branch_then_add_branch(self, testbot, tmp_path):
        repo_dir = _init_sample_repo(tmp_path)
        plugin = self._plugin(testbot)

        testbot.push_message(f"!git follow {repo_dir} main")
        response = testbot.pop_message()
        assert "org/demo" in response
        assert [h for h, _ in plugin["org/demo"]] == ["main"]

        testbot.push_message("!git follow org/demo dev")
        response = testbot.pop_message()
        assert "org/demo" in response
        assert sorted(h for h, _ in plugin["org/demo"]) == ["dev", "main"]

    def test_follow_installed_plugin_by_name_and_allplugins(self, testbot, tmp_path):
        repo_a = _init_sample_repo(tmp_path, name="alpha", branches=("main",))
        repo_b = _init_sample_repo(tmp_path, name="beta", branches=("main",))
        plugin = self._plugin(testbot)

        with patch.object(
            testbot.bot.repo_manager,
            "get_installed_plugin_repos",
            return_value={},
        ):
            testbot.push_message("!git follow allplugins")
            assert "No installed plugin repositories found." in testbot.pop_message()

        installed = {"alpha-plugin": str(repo_a), "beta-plugin": str(repo_b)}
        with patch.object(
            testbot.bot.repo_manager,
            "get_installed_plugin_repos",
            return_value=installed,
        ):
            testbot.push_message("!git follow alpha-plugin")
            resp_single = testbot.pop_message()
            assert "org/alpha" in resp_single

            testbot.push_message("!git follow allplugins")
            resp_all = testbot.pop_message()
            assert "org/alpha" in resp_all
            assert "org/beta" in resp_all

        assert "org/alpha" in plugin
        assert "org/beta" in plugin

    def test_git_poller_reports_new_commits_to_chatroom(self, testbot, tmp_path):
        repo_dir = _init_sample_repo(tmp_path, name="tracked", branches=("main", "dev"))
        plugin = self._plugin(testbot)

        testbot.push_message(f"!git follow {repo_dir}")
        testbot.pop_message()

        new_sha = _add_commit(repo_dir, "main", "feature.txt", "Add awesome feature")

        fake_room = MagicMock(name="room")
        sent_messages = []

        with (
            patch.object(plugin.bot_config, "CHATROOM_PRESENCE", ("#dev-room",), create=True),
            patch.object(plugin, "query_room", return_value=fake_room) as mock_query_room,
            patch.object(plugin, "send", side_effect=lambda to, msg: sent_messages.append((to, msg))),
        ):
            plugin.git_poller()

        mock_query_room.assert_called_once_with("#dev-room")
        assert len(sent_messages) == 2
        assert sent_messages[0] == (fake_room, "/me is about to give you the latest git repo news ...")
        assert sent_messages[1][0] is fake_room
        report = sent_messages[1][1]
        assert "org/tracked:" in report
        assert "Branch main:" in report
        assert new_sha[:6] in report
        assert "Jane Doe" in report
        assert "Add awesome feature" in report
        assert "Branch dev:" not in report

        # Subsequent poll with no new commits sends nothing
        sent_messages.clear()
        with (
            patch.object(plugin.bot_config, "CHATROOM_PRESENCE", ("#dev-room",), create=True),
            patch.object(plugin, "query_room", return_value=fake_room),
            patch.object(plugin, "send", side_effect=lambda to, msg: sent_messages.append((to, msg))),
        ):
            plugin.git_poller()
        assert sent_messages == []

    def test_git_poller_without_chatroom_presence(self, testbot, tmp_path):
        repo_dir = _init_sample_repo(tmp_path, name="quiet", branches=("main",))
        plugin = self._plugin(testbot)

        testbot.push_message(f"!git follow {repo_dir}")
        testbot.pop_message()

        new_sha = _add_commit(repo_dir, "main", "update.txt", "Silent commit")

        with (
            patch.object(plugin.bot_config, "CHATROOM_PRESENCE", (), create=True),
            patch.object(plugin, "send") as mock_send,
        ):
            plugin.git_poller()

        mock_send.assert_not_called()
        assert dict(plugin["org/quiet"])["main"].hex() == new_sha

    def test_git_poller_handles_missing_head_gracefully(self, testbot, tmp_path):
        repo_dir = _init_sample_repo(tmp_path, name="pruned", branches=("main", "temp"))
        plugin = self._plugin(testbot)

        testbot.push_message(f"!git follow {repo_dir}")
        testbot.pop_message()

        # Simulate a tracked branch disappearing from local bare repo heads
        bare_repo = Repo(plugin.human_to_path("org/pruned"))
        bare_repo.delete_head("temp", force=True)
        upstream = Repo(repo_dir)
        upstream.delete_head("temp", force=True)

        _add_commit(repo_dir, "main", "next.txt", "Keep going")

        with (
            patch.object(plugin.bot_config, "CHATROOM_PRESENCE", (), create=True),
            patch.object(plugin, "send"),
        ):
            plugin.git_poller()

        assert [h for h, _ in plugin["org/pruned"]] == ["main"]

    def test_fetch_all_heads_handles_empty_remote(self, testbot, tmp_path):
        repo_dir = _init_sample_repo(tmp_path, name="emptycheck", branches=("main",))
        plugin = self._plugin(testbot)

        testbot.push_message(f"!git follow {repo_dir}")
        testbot.pop_message()

        with patch("gitbot.gitbot.Git.ls_remote", return_value=""):
            assert plugin.fetch_all_heads("org/emptycheck") == []
