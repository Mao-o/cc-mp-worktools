"""`claude plugin validate` の実際の出力 (CLI 2.1.332、2026-12-01 に採取。パスだけ置き換えた)。"""

PLUGIN_WARNING_WITH_DIRECTORY_CHECKS = """Validating plugin manifest: /fx/plugins/p/.claude-plugin/plugin.json

⚠ Found 1 warning:

  ❯ bogus: Unknown field 'bogus'. Claude Code ignores it at load time.

Provides:

  ❯ skills: p:p

Hosts not read for: skills (1)

Plugin directory checks for /fx/plugins/p. The plugin directory is the catalog that plugins are submitted to; this is a subset of what it runs.

✘ Found 1 problem the plugin directory refuses a submission for:

  ❯ README.md: README missing (README_MISSING). This plugin has no README.md.
    Fix: Add a README.md to the plugin folder.

⚠ Found 1 plugin directory warning:

  ❯ .claude-plugin/plugin.json icon: No icon (ICON_MISSING). No icon found in the plugin.
    Fix: Add a square PNG to the plugin folder at .claude-plugin/icon.png.

About these checks:

  ❯ The repository root was taken to be /fx, the nearest parent folder with a .git folder or file.

These plugin directory checks do not change the result below. To fail on problems the directory refuses a submission for, run this command with --profile directory.

The directory also runs a safety scan and a policy review that this command does not.

✔ Validation passed with warnings
"""

PLUGIN_OK_WITH_DIRECTORY_WARNING = """Validating plugin manifest: /fx/plugins/p/.claude-plugin/plugin.json

Plugin directory checks for /fx/plugins/p. The plugin directory is the catalog that plugins are submitted to; this is a subset of what it runs.

⚠ Found 1 plugin directory warning:

  ❯ .claude-plugin/plugin.json icon: No icon (ICON_MISSING). No icon found in the plugin.

These plugin directory checks do not change the result below.

The directory also runs a safety scan and a policy review that this command does not.

✔ Validation passed
"""

PLUGIN_ERROR = """Validating plugin manifest: /fx/plugins/p/.claude-plugin/plugin.json

✘ Found 2 errors:

  ❯ name: Plugin name cannot contain spaces. Use kebab-case (e.g., "my-plugin")
  ❯ version: Invalid input: expected string, received number

Plugin directory checks for /fx/plugins/p. The plugin directory is the catalog that plugins are submitted to; this is a subset of what it runs.

⚠ Found 1 plugin directory warning:

  ❯ .claude-plugin/plugin.json icon: No icon (ICON_MISSING).

These plugin directory checks do not change the result below.

The directory also runs a safety scan and a policy review that this command does not.

✘ Validation failed
"""

MARKETPLACE_WARNINGS_WITH_ADVICE = """Validating marketplace manifest: /fx/.claude-plugin/marketplace.json

⚠ Found 2 warnings:

  ❯ bogusTop: Unknown field 'bogusTop'. Claude Code ignores it at load time.
  ❯ plugins[0].version: Entry declares version "0.2.0" but plugins/p/.claude-plugin/plugin.json says "0.1.0". At install time, plugin.json wins.

ℹ Advice (does not change the verdict):
  ❯ /fx/plugins/p/README.md: This README has no line that installs "p" from a marketplace.
      /plugin install p --marketplace <owner>/<repo>

✔ Validation passed with warnings
"""

MARKETPLACE_OK = """Validating marketplace manifest: /fx/.claude-plugin/marketplace.json

✔ Validation passed
"""
