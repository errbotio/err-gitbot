err-gitbot
==========

*This is a plugin for [errbot](https://errbot.io/)
to follow git repositories and report new commits.*


Installation
------------

### Using Errbot's `!repos install`

Execute `!repos install errbotio/err-gitbot`.

Dependencies can be installed using `pip install -r requirements.txt` on the command line
or automatically by the bot by setting `AUTOINSTALL_DEPS = True` in your `config.py`.

### Using `pip` (entry point package)

```bash
pip install git+https://github.com/errbotio/err-gitbot.git
```

Errbot will automatically discover the plugin via the `errbot.plugins` entry point.


Usage
-----

Execute `!help GitBot` to get an overview of available commands.

Note: Commit notifications are sent to the first chatroom configured in `CHATROOM_PRESENCE`.

### Examples

Track all branches of a repository:

```text
!git follow https://github.com/errbotio/err-gitbot.git
```

Track specific branches of a repository:

```text
!git follow https://github.com/errbotio/err-gitbot.git master develop
```

Add another branch to an already tracked repository using its symbolic name:

```text
!git follow errbotio/err-gitbot staging
```

Follow all currently installed Errbot plugin repositories:

```text
!git follow allplugins
```

Stop tracking a specific branch or an entire repository:

```text
!git unfollow errbotio/err-gitbot staging
!git unfollow errbotio/err-gitbot
```

List all currently followed repositories and branches:

```text
!git following
```


Testing & Development
---------------------

Requires Python 3.12 or newer.

1. Create a virtual environment and install the plugin with development dependencies:

   ```bash
   python3 -m venv .venv
   source .venv/bin/activate
   pip install ".[dev]"
   ```

2. Run the test suite:

   ```bash
   pytest -v
   ```

3. Run linting, import sorting, and formatting checks (or install the git pre-commit hook):

   ```bash
   ruff check .
   ruff format --check .
   ```

   To run checks automatically before every commit:

   ```bash
   pre-commit install
   pre-commit run --all-files
   ```
