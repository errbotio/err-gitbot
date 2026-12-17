import os
import shutil
from datetime import datetime

from errbot import BotPlugin, botcmd
from errbot.repo_manager import human_name_for_git_url
from git import Git, Repo

POLLING_TIME = 600


class GitBot(BotPlugin):
    def git_poller(self):
        self.log.debug("Poll the git repos")
        history_msgs = {}

        for human_name in list(self.keys()):
            initial_state = self[human_name]
            initial_state_dict = dict(initial_state)
            self.log.debug("fetch all heads of %s...", human_name)
            self.fetch_all_heads(human_name)
            new_state_dict = dict(self.get_heads_revisions(human_name))
            history_msg = ""
            new_stuff = False
            for head, old_sha in initial_state_dict.items():
                if head in new_state_dict and old_sha != new_state_dict[head]:
                    self.log.debug("%s: %s -> %s", head, old_sha.hex(), new_state_dict[head].hex())
                    new_stuff = True

            if new_stuff:
                log = self.git_log(self.history_since_rev(human_name, initial_state))
                for head, commits in log.items():
                    if commits:  # don't log the empty branches
                        history_msg += f"  Branch {head}:\n    "
                        history_msg += "\n    ".join(commits) + "\n"
                if history_msg:
                    history_msgs[human_name] = history_msg
            self.log.debug("Saving the shelf")
            self[human_name] = [(head, sha) for head, sha in new_state_dict.items() if head in initial_state_dict]

        chatroom_presence = getattr(self.bot_config, "CHATROOM_PRESENCE", ())
        if history_msgs and chatroom_presence:
            room = self.query_room(chatroom_presence[0])
            self.send(room, "/me is about to give you the latest git repo news ...")
            for repo, changes in history_msgs.items():
                msg = f"{repo}:\n{changes}"
                self.log.debug("Send:\n%s", msg)
                self.send(room, msg)

    def activate(self):
        super().activate()
        self.start_poller(POLLING_TIME, self.git_poller)

    def _git_follow_url(self, git_url, heads_to_follow):
        human_name = human_name_for_git_url(git_url)
        if human_name in self:
            self.fetch_all_heads(human_name)
            current_entry = self[human_name]
        else:
            human_name = self.clone(git_url)
            current_entry = []

        current_entry_dict = dict(current_entry)
        all_heads = self.get_heads_revisions(human_name)
        if heads_to_follow:
            current_entry = [pair for pair in all_heads if pair[0] in heads_to_follow or pair[0] in current_entry_dict]
        else:
            current_entry = all_heads
        self[human_name] = current_entry
        return self.git_following(None, None)

    def human_to_path(self, human_name):
        return os.path.join(self.plugin_dir, "git_repos", human_name)

    def clone(self, url):
        human_name = human_name_for_git_url(url)
        path = self.human_to_path(human_name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        g = Git()
        g.clone(url, path, bare=True)
        return human_name

    def remove_repo(self, human_name):
        path = self.human_to_path(human_name)
        if os.path.exists(path):
            shutil.rmtree(path)

    def fetch_all_heads(self, human_name):
        path = self.human_to_path(human_name)
        g = Git(path)
        self.log.debug("fetch_all_heads from %s", path)
        remote_heads_string = g.ls_remote("origin", heads=True)
        branches = [
            line.split("\t", 1)[1].removeprefix("refs/heads/")
            for line in remote_heads_string.splitlines()
            if "\t" in line
        ]
        repo = Repo(path)
        origin = repo.remotes.origin
        result = []
        for branch in branches:
            self.log.debug("fetching = %s", branch)
            result.extend(origin.fetch(f"+{branch}:{branch}"))

        self.log.debug("result = %s", result)
        return result

    def get_heads_revisions(self, human_name):
        path = self.human_to_path(human_name)
        repo = Repo(path)
        return [(h.name, h.commit.binsha) for h in repo.heads]

    def history_since_rev(self, human_name, previous_heads_revisions):
        repo = Repo(self.human_to_path(human_name))
        heads = repo.heads
        result = {}
        for head_name, previous_commit in previous_heads_revisions:
            if head_name not in heads:
                continue
            revs = f"{previous_commit.hex()}..{heads[head_name].commit.hexsha}"
            commit_list = list(repo.iter_commits(revs))
            result[head_name] = commit_list
        self.log.debug("%s, found this history_since_rev %s", human_name, result)
        return result

    def git_log(self, head_commits):
        """Represent a mapping of branch commits as formatted log strings."""
        result = {}
        for head, commits in head_commits.items():
            self.log.debug("git log of %s", head)
            result[head] = [
                f"{commit.hexsha[:6]} {commit.author.name:>20} "
                f"{datetime.fromtimestamp(commit.committed_date).isoformat():>20} -- {commit.summary}"
                for commit in commits
            ]
            self.log.debug("%s", result[head])
        return result

    @botcmd(split_args_with=" ", admin_only=True)
    def git_follow(self, mess, args):
        """Follow the given git repository url and be notified when somebody commits something on it.

        The first argument is the git url.
        The next optional arguments are the heads to follow.
        If no optional arguments are given, just follow all the heads.

        You can alternatively put a name of a plugin or 'allplugins' to follow
        the changes of the installed errbot plugins.
        """
        args = [arg for arg in args if arg]
        if len(args) < 1:
            return "You need at least a parameter"
        git_name = args[0]
        installed_plugin_repos = self._bot.repo_manager.get_installed_plugin_repos()
        if git_name == "allplugins":
            if not installed_plugin_repos:
                return "No installed plugin repositories found."
            result = ""
            for url in installed_plugin_repos.values():
                result = self._git_follow_url(url, None)  # follow everything
            return result
        if git_name in installed_plugin_repos:
            git_name = installed_plugin_repos[git_name]  # transform the symbolic name to the url

        heads_to_follow = args[1:] if len(args) > 1 else None
        return self._git_follow_url(git_name, heads_to_follow)

    @botcmd(split_args_with=" ", admin_only=True)
    def git_unfollow(self, mess, args):
        """Unfollow the given git repository url or specific heads.

        The first argument is the repository name.
        The next optional arguments are the heads to unfollow.
        If no optional arguments are given, just unfollow the repo completely.
        """
        args = [arg for arg in args if arg]
        if len(args) < 1:
            return "You need a parameter"
        human_name = str(args[0])
        heads_to_unfollow = args[1:] if len(args) > 1 else None

        if human_name not in self:
            return f"I cannot find {human_name} repos"

        if heads_to_unfollow:
            self[human_name] = [(head, sha) for head, sha in self[human_name] if head not in heads_to_unfollow]
            removed = ",".join(heads_to_unfollow)
            return f"Heads {removed} have been removed from {human_name}\n\n{self.git_following(None, None)}"

        self.remove_repo(human_name)
        del self[human_name]
        return f"{human_name} has been removed.\n\n{self.git_following(None, None)}"

    @botcmd
    def git_following(self, mess, args):
        """Print out which git repositories and branches the bot is following."""
        if not self:
            return "You have no entry, please use !git follow to add some"
        entries = [
            f"\n{human_name}:\n" + "\n".join(f"\t{head}" for head, _ in current_entry)
            for human_name, current_entry in self.items()
        ]
        return "\nYou are currently following those repos:\n" + "\n".join(entries)
