"""Fixture-based tests for scripts/parse-llms-txt.py (profile-driven loader).

Each fixture reproduces one page shape measured on a real site
(docs/generic-llms-txt-source.md): frontmatter pages with a ``title:``
(Next.js) or only a ``url:`` (Vite / Vitest), ``Source: <url>`` delimited
pages (Drizzle), H1 pages without URLs (Zod), H1 pages behind an empty banner
heading (Hono) and frontmatter pages whose URL is a Markdown link amid
boilerplate lines (Cloudflare per-product files). No network access: every
CLI test passes ``--file``.
"""

import contextlib
import io
import json
import os
import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import _loader  # noqa: F401  (side effect: adds scripts/ to sys.path)
import _common  # noqa: E402

generic = _loader.load_script("parse-llms-txt.py")


def _lines(text: str) -> list[str]:
    return text.splitlines(keepends=True)


def _profile(**raw) -> dict:
    return generic._validate_profile("sources.json", "site", {"url": "https://example.com/llms-full.txt", **raw})


FRONTMATTER_TITLE = """\
# Site Documentation

> preamble before the first page

---
title: Getting Started
description: First steps.
url: "https://example.com/docs/start"
---

# Getting Started

Intro.

---

Note: a horizontal rule followed by prose is not a page boundary.

```yaml
---
title: Example frontmatter inside a code sample
---
```

---
title: Install
url: "https://example.com/docs/install"
---

# Install

## Requirements
"""

FRONTMATTER_URL_ONLY = """\
---
url: /guide.md
---
# Guide

## Overview

---

Prose after a rule.

---
url: /guide/why.md
---
# Why
"""

LINE_FENCED = """\
Source: https://example.com/docs/a

# Page A

```ts
const x = 1;
```ts
Source: https://example.com/not-a-page
```

```md
    Source: https://example.com/indented-closer-case
    ```

Source: https://example.com/docs/b

# Page B
"""

LINE_SOURCE = """\
# Site

> intro

Source: https://example.com/docs/a

# Page A

Source: see the table below for details.

```ts
const x = 1;
```

Source: https://example.com/docs/b

import Thing from '@mdx/Thing';

no heading here
"""

H1_NO_URL = """\
# Site

intro

# Schemas

## Strings

```bash
# a shell comment is not a page
npm install site
```

# Errors

## Formatting
"""

H1_BANNER = """\
<SYSTEM>This is the full developer documentation for Site.</SYSTEM>

# Start of Site documentation

# Site

Intro.

```ts
# not a page
```

# Routing

## Basics
"""

CLOUDFLARE_LIKE = """\
---
title: Product
image: https://example.com/product/og.png
---

[Skip to content](#main-content)

> Documentation Index
> Fetch the complete documentation index at: https://example.com/product/llms.txt
> Use this file to discover all available pages before exploring further.

# Product

Last updated Apr 30, 2026|Copy as Markdown| [View as Markdown](https://example.com/product/index.md)| [Agent setup](https://example.com/agent-setup/)

Product intro.

```md
> Documentation Index
```

---
title: Getting started
---

[Skip to content](#main-content)

# Getting started

Last updated Aug 25, 2026|Copy as Markdown| [View as Markdown](https://example.com/product/get-started/index.md)| [Agent setup](https://example.com/agent-setup/)

Steps.
"""

CLOUDFLARE_DROP = [
    r"^\[Skip to content\]\(#main-content\)$",
    r"^> (Documentation Index|Fetch the complete documentation index at:|Use this file to discover all available pages)",
    r"^Last updated .*\|Copy as Markdown\|",
]

MINTLIFY = """\
# Bytecode Caching
Source: https://example.com/docs/bytecode

Intro.

# ESM (an H1 inside the page body, not a page)

```bash
# a shell comment
```

## Usage

# CSS
Source: https://example.com/docs/css

Styles.
"""

VERCEL_LIKE = """\
# Site documentation

Preamble.

DELIM
title: "Access tokens"
description: "Create and scope tokens"
source: "https://example.com/docs/access-tokens"
DELIM

Body A.

DELIM
title: "Forbidden properties"
description: "Learn how to disallow reading from,
writing to, and/or calling one or more properties"
source: "https://example.com/docs/forbidden"
DELIM

**Important:** a bold line that is not a YAML key.

DELIM

Prose between two long rules is not a page.

DELIM
""".replace("DELIM", "-" * 80)

CODEX_LIKE = """\
# Site — full documentation

> preamble

# Administration

---

# Agent approvals

Body.

---

# Configuration

---

# Config basics

Body.
"""


# Cut from platform.claude.com's llms-full.txt (2026-10-30): a page whose
# frontmatter carries a long ``featureMetadata`` block (35 lines up to the
# closing ``---``), after a page with a short one.
PLATFORM_LONG_FRONTMATTER = """\
---
title: Streaming Messages
url: https://platform.claude.com/docs/en/build-with-claude/streaming
description: Stream responses.
---

When creating a Message, you can set `"stream": true`.

## Streaming with SDKs

Body.


---
title: Structured outputs
url: https://platform.claude.com/docs/en/build-with-claude/structured-outputs
description: Get validated JSON results from agent workflows
featureMetadata:
  status: ga
  zdr:
    eligibility: qualified
    note: "Excludes [Covered Models](https://platform.claude.com/docs/en/manage-claude/api-and-data-retention#model-specific-data-retention-requirements). Your prompts and Claude's outputs are not stored."
  supportedModels:
    - claude-fable-5-1
    - claude-mythos-5-1
    - claude-fable-5
    - claude-mythos-5
    - claude-mythos-preview
    - claude-opus-5-5
    - claude-opus-5
    - claude-sonnet-5-5
    - claude-sonnet-5
    - claude-haiku-5-5
    - claude-haiku-4-5-20251001
    - claude-opus-4-8
    - claude-opus-4-7
    - claude-opus-4-6
    - claude-sonnet-4-6
    - claude-opus-4-5-20251101
    - claude-sonnet-4-5-20250929
  supportedPlatforms:
    Claude API: ga
    Claude Platform on AWS: ga
    Claude Models on Google Cloud (Anthropic managed): ga
    Amazon Bedrock: ga
    Amazon Bedrock (InvokeModel): ga
    Claude Models on Google Cloud (Google managed): ga
    Microsoft Foundry: ga
---

Structured outputs constrain Claude's responses to follow a specific schema.

## Why use structured outputs

Body.
"""


class SplitTest(unittest.TestCase):
    def test_frontmatter_with_title(self):
        docs = generic.split_documents(_lines(FRONTMATTER_TITLE), _profile(split="frontmatter", page_url="frontmatter:url"))
        self.assertEqual([d["title"] for d in docs], ["Getting Started", "Install"])
        self.assertEqual(docs[0]["url"], "https://example.com/docs/start")
        self.assertEqual(docs[0]["description"], "First steps.")
        # the rule + prose and the fenced example stay inside the first page
        self.assertIn("Note: a horizontal rule followed by prose is not a page boundary.\n", docs[0]["body_lines"])

    def test_frontmatter_with_url_only_and_relative_urls(self):
        profile = _profile(split="frontmatter", frontmatter_key="url", page_url="frontmatter:url",
                           url_base="https://example.com")
        docs = generic.split_documents(_lines(FRONTMATTER_URL_ONLY), profile)
        self.assertEqual([d["title"] for d in docs], ["Guide", "Why"])  # title from the first heading
        self.assertEqual([d["url"] for d in docs], ["https://example.com/guide.md", "https://example.com/guide/why.md"])

    def test_line_prefix_pages(self):
        docs = generic.split_documents(_lines(LINE_SOURCE), _profile(split="line", line_prefix="Source: "))
        self.assertEqual([d["url"] for d in docs], ["https://example.com/docs/a", "https://example.com/docs/b"])
        # a prefix line without a URL is prose, not a boundary
        self.assertIn("Source: see the table below for details.\n", docs[0]["body_lines"])
        self.assertEqual(docs[0]["title"], "Page A")
        self.assertEqual(docs[1]["title"], "b")  # no heading: last URL segment

    def test_line_split_skips_fenced_examples(self):
        # a fenced example of the delimiter is not a page; ```ts inside a fence
        # does not close it, and an indented ``` does
        docs = generic.split_documents(_lines(LINE_FENCED), _profile(split="line", line_prefix="Source: "))
        self.assertEqual([d["url"] for d in docs], ["https://example.com/docs/a", "https://example.com/docs/b"])

    def test_unclosed_fence_does_not_swallow_later_pages(self):
        text = (
            "Source: https://example.com/docs/a\n\n# A\n\n```ts\nconst broken = 1;\n\n"
            "Source: https://example.com/docs/b\n\n# B\n\nSource: https://example.com/docs/c\n\n# C\n"
        )
        docs = generic.split_documents(_lines(text), _profile(split="line", line_prefix="Source: "))
        self.assertEqual([d["title"] for d in docs], ["A", "B", "C"])

    def test_line_title_skips_fenced_headings(self):
        # ```ts inside a fence does not close it, so "# Example" stays code
        text = (
            "Source: https://example.com/docs/a\n\n```md\n```ts\n# Example\n```\n\n# Real title\n"
        )
        docs = generic.split_documents(_lines(text), _profile(split="line", line_prefix="Source: "))
        self.assertEqual(docs[0]["title"], "Real title")

    def test_line_split_honours_page_url(self):
        # the delimiter still splits pages, but "none" publishes no URL
        docs = generic.split_documents(_lines(LINE_SOURCE), _profile(split="line", line_prefix="Source: ", page_url="none"))
        self.assertEqual(len(docs), 2)
        self.assertEqual({d["url"] for d in docs}, {""})

    def test_h1_pages_without_urls(self):
        docs = generic.split_documents(_lines(H1_NO_URL), _profile(split="h1"))
        self.assertEqual([d["title"] for d in docs], ["Site", "Schemas", "Errors"])
        self.assertEqual({d["url"] for d in docs}, {""})

    def test_h1_after_a_code_block_in_an_mdx_comment(self):
        # "``` */}" closes the block opened inside the comment
        text = (
            "# Unions\n\n{/* For convenience:\n\n  ```ts\n"
            "  const either = z.string().or(z.number());\n  ``` */}\n\n# Mini\n\nbody\n"
        )
        docs = generic.split_documents(_lines(text), _profile(split="h1"))
        self.assertEqual([d["title"] for d in docs], ["Unions", "Mini"])

    def test_skip_empty_drops_banner_headings(self):
        docs = generic.split_documents(_lines(H1_BANNER), _profile(split="h1", skip_empty=True))
        self.assertEqual([d["title"] for d in docs], ["Site", "Routing"])
        # without skip_empty the banner is kept as an (empty) page
        kept = generic.split_documents(_lines(H1_BANNER), _profile(split="h1"))
        self.assertEqual(kept[0]["title"], "Start of Site documentation")

    def test_link_page_url_and_drop_lines(self):
        profile = _profile(split="frontmatter", page_url="link:View as Markdown", drop_lines=CLOUDFLARE_DROP)
        docs = generic.split_documents(_lines(CLOUDFLARE_LIKE), profile)
        self.assertEqual([d["title"] for d in docs], ["Product", "Getting started"])
        # the URL is read from a line that drop_lines then removes
        self.assertEqual([d["url"] for d in docs],
                         ["https://example.com/product/index.md", "https://example.com/product/get-started/index.md"])
        body = "".join(docs[0]["body_lines"])
        self.assertNotIn("Skip to content", body)
        self.assertNotIn("Fetch the complete documentation index", body)
        self.assertNotIn("Copy as Markdown", body)
        self.assertIn("Product intro.", body)
        # a matching line inside a code fence is content, not boilerplate
        self.assertIn("> Documentation Index\n", docs[0]["body_lines"])

    def test_link_page_url_ignores_links_with_spaces_and_other_text(self):
        body = _lines("[Edit](https://example.com/e)\n[View as Markdown](not a url)\n[View as Markdown](https://example.com/p.md)\n")
        self.assertEqual(generic._link_url(body, "View as Markdown"), "https://example.com/p.md")
        self.assertEqual(generic._link_url(body, "Missing"), "")

    def test_h1_needs_url_folds_body_h1_into_the_page(self):
        profile = _profile(split="h1", page_url="line:Source: ", h1_needs_url=True)
        docs = generic.split_documents(_lines(MINTLIFY), profile)
        self.assertEqual([d["title"] for d in docs], ["Bytecode Caching", "CSS"])
        self.assertEqual([d["url"] for d in docs], ["https://example.com/docs/bytecode", "https://example.com/docs/css"])
        body = "".join(docs[0]["body_lines"])
        self.assertIn("# ESM (an H1 inside the page body, not a page)", body)
        self.assertIn("## Usage", body)
        # the folded H1 is a section of its own, with its subsections under it
        self.assertEqual(docs[0]["min_level"], 1)
        paths = [sec["heading_path"] for sec in _common.extract_sections(docs[0]["body_lines"], min_level=1)]
        self.assertIn("ESM (an H1 inside the page body, not a page)/Usage", paths)
        # without h1_needs_url the body H1 is a (URL-less) page of its own
        plain = generic.split_documents(_lines(MINTLIFY), _profile(split="h1", page_url="line:Source: "))
        self.assertEqual(len(plain), 3)

    def test_frontmatter_delimiter_and_multiline_quoted_value(self):
        profile = _profile(split="frontmatter", frontmatter_delimiter="-" * 80, page_url="frontmatter:source")
        docs = generic.split_documents(_lines(VERCEL_LIKE), profile)
        self.assertEqual([d["title"] for d in docs], ["Access tokens", "Forbidden properties"])
        self.assertEqual(docs[1]["url"], "https://example.com/docs/forbidden")
        self.assertEqual(docs[1]["description"],
                         "Learn how to disallow reading from, writing to, and/or calling one or more properties")
        # the long rules around plain prose stay inside the second page
        self.assertIn("Prose between two long rules is not a page.\n", docs[1]["body_lines"])

    def test_unclosed_quote_does_not_drop_the_page(self):
        text = (
            "---\ntitle: A\ndescription: \"never closed\n---\n\nBody A.\n\n"
            "---\ntitle: B\n---\n\nBody B.\n"
        )
        docs = generic.split_documents(_lines(text), _profile(split="frontmatter"))
        self.assertEqual([d["title"] for d in docs], ["A", "B"])
        self.assertIn("Body A.\n", docs[0]["body_lines"])

    def test_unquoted_value_continued_on_an_unindented_line(self):
        # Cloudflare (Browser Rendering) runs a description on to the next line
        text = (
            "---\ntitle: Quick Actions timeouts\ndescription: Browser Rendering uses several timers\n"
            "If any of these timers exceed their limit, the request fails.\nimage: https://example.com/a.png\n---\n\n"
            "# Quick Actions timeouts\n\nBody.\n"
        )
        docs = generic.split_documents(_lines(text), _profile(split="frontmatter"))
        self.assertEqual([d["title"] for d in docs], ["Quick Actions timeouts"])
        self.assertEqual(docs[0]["description"],
                         "Browser Rendering uses several timers If any of these timers exceed their limit, the request fails.")

    def test_markdown_after_a_rule_is_still_not_frontmatter(self):
        # a rule, a key-shaped line, then Markdown: the continuation rule must
        # not swallow a heading or a list into a "frontmatter" block
        # ("- item" is not here: a YAML list line has always been accepted, for "tags:")
        for tail in ("# Heading\n", "> quote\n", "[link](https://example.com)\n", "| a | b |\n"):
            with self.subTest(tail=tail):
                text = "---\ntitle: Page\n---\n\nBody.\n\n---\ntitle: looks like a key\n" + tail + "---\n"
                docs = generic.split_documents(_lines(text), _profile(split="frontmatter"))
                self.assertEqual([d["title"] for d in docs], ["Page"])

    def test_closes_double_quote_respects_escapes(self):
        self.assertTrue(generic._closes_double_quote('end"'))
        self.assertFalse(generic._closes_double_quote('end\\"'))
        self.assertTrue(generic._closes_double_quote('end\\\\"'))
        self.assertFalse(generic._closes_double_quote("no quote"))

    def test_long_frontmatter_block_is_a_page(self):
        # platform.claude.com, cut from its llms-full.txt (2026-10-30): the
        # featureMetadata block of a page runs to 35 lines. Under a 30-line
        # lookahead it was not a page and its body ran into the page before
        # (81 of 826 pages, Structured outputs and Strict tool use among them)
        profile = generic._read_sources_file(generic.PRESETS_FILE)["claude-platform"]
        docs = generic.split_documents(_lines(PLATFORM_LONG_FRONTMATTER), profile)
        self.assertEqual([d["title"] for d in docs], ["Streaming Messages", "Structured outputs"])
        self.assertEqual(docs[1]["url"], "https://platform.claude.com/docs/en/build-with-claude/structured-outputs")
        self.assertEqual(docs[1]["description"], "Get validated JSON results from agent workflows")
        self.assertTrue(docs[1]["body_lines"][1].startswith("Structured outputs constrain"))
        self.assertNotIn("supportedModels:\n", "".join(docs[0]["body_lines"]))

    def test_frontmatter_lookahead_boundary(self):
        # the closing delimiter may sit at most _FM_LOOKAHEAD - 1 lines after
        # the opening one; one line further the block is not frontmatter
        limit = generic._FM_LOOKAHEAD
        self.assertGreaterEqual(limit, 200)

        def block(items: int) -> list[str]:
            return _lines("---\ntitle: T\nmodels:\n" + "  - m\n" * items + "---\n\nBody.\n")

        inside = block(limit - 4)
        self.assertEqual(inside.index("---\n", 1), limit - 1)
        hit = generic._frontmatter_at(inside, 0, "title")
        self.assertIsNotNone(hit)
        self.assertEqual(hit[1], limit)
        self.assertEqual(len(hit[2]["models"]), limit - 4)
        self.assertIsNone(generic._frontmatter_at(block(limit - 3), 0, "title"))

    def test_skip_empty_treats_a_rule_only_body_as_empty(self):
        docs = generic.split_documents(_lines(CODEX_LIKE), _profile(split="h1", skip_empty=True))
        self.assertEqual([d["title"] for d in docs],
                         ["Site — full documentation", "Agent approvals", "Config basics"])


# Cut down from Zod's llms-full.txt (Migration guide -> Release notes): a
# code block written inside an MDX comment is closed with two backticks (a
# typo upstream), and the comment then ends with ``*/}``. MDX never renders
# the comment, so "# Release notes" is the next page.
ZOD_MDX_COMMENT_UNCLOSED = """\
# Migration guide

Some migration text.

{/* ## Changed: `.refine()`

  ```ts
  const longString = z.string().refine((val) => val.length > 10, {
  error: (issue) => `${issue.input} is not more than 10 characters`,
  });
  ``
  */}


# Release notes

After a year of active development: Zod 4 is now stable!

## Stringbool

```ts
const strbool = z.stringbool();
```
"""

# Cut down from Render's llms-full.txt (Docker on Render -> Deploy a
# Prebuilt Docker Image): a code block opened inside a blockquote
# (``>    ```) and closed outside it.
RENDER_BLOCKQUOTE_FENCE = """\
# Docker on Render

> *To run multiple commands, provide them to `/bin/sh -c`.*
>
>    For example, here's a *Docker Command* for a Django service:
>
>    ```
   /bin/sh -c python manage.py migrate && gunicorn myapp.wsgi:application
   ```
>
>    If your Docker image includes Bash, you can use `/bin/bash -c` instead.

Note that you can't customize the command that Render uses to build your image.


# Deploy a Prebuilt Docker Image

You can deploy a prebuilt Docker image to any of the following Render service types.

## Image requirements

The image must be built for linux/amd64.
"""


class SplitH1KeepsPagesAfterBrokenFenceTest(unittest.TestCase):
    """An H1 page after a code block whose closer is lost (inside an MDX
    comment) or written outside the blockquote that opened it stays a page
    of its own instead of being folded into the page before it."""

    def _docs(self, text: str) -> list[dict]:
        return generic.split_documents(_lines(text), _profile(split="h1"))

    def test_mdx_comment_end_closes_block_opened_inside_it(self):
        docs = self._docs(ZOD_MDX_COMMENT_UNCLOSED)
        self.assertEqual([d["title"] for d in docs], ["Migration guide", "Release notes"])
        # the next page's sections are its own, not the previous page's
        self.assertEqual([s["title"] for s in _common.extract_sections(docs[1]["body_lines"])],
                         ["Stringbool"])

    def test_blockquote_fence_does_not_swallow_next_h1(self):
        docs = self._docs(RENDER_BLOCKQUOTE_FENCE)
        self.assertEqual([d["title"] for d in docs],
                         ["Docker on Render", "Deploy a Prebuilt Docker Image"])
        self.assertEqual([s["title"] for s in _common.extract_sections(docs[1]["body_lines"])],
                         ["Image requirements"])

    def test_unclosed_quoted_fence_ends_with_the_blockquote(self):
        """CommonMark: a block opened inside a blockquote ends when the
        blockquote ends (a truly blank line), closer or not."""
        cases = {
            "no closer": "> ```js\n> foo()\n",
            "no closer, later fence pair": "> ```\n> foo\n\nText\n\n```\nx\n```\n",
            "prose that looks like a fence": "> ``` starts a code block\n",
        }
        for label, middle in cases.items():
            with self.subTest(label):
                docs = self._docs("# P1\n" + middle + "\n# P2\nbody\n")
                self.assertEqual([d["title"] for d in docs], ["P1", "P2"])


class ProfileValidationTest(unittest.TestCase):
    def load(self, data) -> tuple[int, str]:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp, "sources.json")
            path.write_text(data if isinstance(data, str) else json.dumps(data), encoding="utf-8")
            code, _out, err = _loader.run_cli(generic, ["parse-llms-txt.py", "sources", "--sources-file", str(path)])
            return code, err

    def test_rejects_bad_profiles(self):
        ok = {"url": "https://example.com/llms-full.txt", "split": "h1"}
        cases = {
            "path-like name": {"sources": {"../x": ok}},
            "unknown key": {"sources": {"x": {**ok, "typo": 1}}},
            "bad split": {"sources": {"x": {**ok, "split": "h2"}}},
            "non-http url": {"sources": {"x": {**ok, "url": "file:///etc/passwd"}}},
            "line without prefix": {"sources": {"x": {**ok, "split": "line"}}},
            "frontmatter_key on h1": {"sources": {"x": {**ok, "frontmatter_key": "url"}}},
            "bad page_url": {"sources": {"x": {**ok, "page_url": "header:url"}}},
            "non-string description": {"sources": {"x": {**ok, "description": 3}}},
            "frontmatter page_url on h1": {"sources": {"x": {**ok, "page_url": "frontmatter:url"}}},
            "unknown top level": {"sources": {"x": ok}, "extra": 1},
            "empty link page_url": {"sources": {"x": {**ok, "page_url": "link: "}}},
            "drop_lines not a list": {"sources": {"x": {**ok, "drop_lines": "^x"}}},
            "drop_lines bad regex": {"sources": {"x": {**ok, "drop_lines": ["("]}}},
            "skip_empty not bool": {"sources": {"x": {**ok, "skip_empty": "yes"}}},
            "non-http index_url": {"sources": {"x": {**ok, "index_url": "llms.txt"}}},
            "h1_needs_url without page_url": {"sources": {"x": {**ok, "h1_needs_url": True}}},
            "h1_needs_url not bool": {"sources": {"x": {**ok, "page_url": "line:Source: ", "h1_needs_url": 1}}},
            "h1_needs_url on frontmatter": {"sources": {"x": {**ok, "split": "frontmatter", "page_url": "link:x",
                                                              "h1_needs_url": True}}},
            "frontmatter_delimiter on h1": {"sources": {"x": {**ok, "frontmatter_delimiter": "---"}}},
            "bad frontmatter_delimiter": {"sources": {"x": {**ok, "split": "frontmatter", "frontmatter_delimiter": "=="}}},
            "not json": "{",
        }
        for label, data in cases.items():
            with self.subTest(label):
                code, err = self.load(data)
                self.assertEqual(code, 1)
                self.assertIn("README", err)

    def test_missing_file_points_to_the_readme(self):
        code, _out, err = _loader.run_cli(generic, ["parse-llms-txt.py", "sources", "--sources-file", "/nonexistent/sources.json"])
        self.assertEqual(code, 1)
        self.assertIn("README", err)


class PresetsTest(unittest.TestCase):
    """Bundled presets: always available, overridable, and well-formed."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.config = Path(self._tmp.name)
        # no $LLMS_DOCS_SOURCES_FILE, and an empty config dir: presets only
        env = {k: v for k, v in os.environ.items() if k != generic.SOURCES_ENV}
        env["XDG_CONFIG_HOME"] = str(self.config)
        self._env = mock.patch.dict(os.environ, env, clear=True)
        self._env.start()

    def tearDown(self):
        self._env.stop()
        self._tmp.cleanup()

    def test_presets_work_without_a_sources_file(self):
        code, out, err = _loader.run_cli(generic, ["parse-llms-txt.py", "sources"])
        self.assertEqual(code, 0, err)
        self.assertIn("not present, presets only", out)
        self.assertRegex(out, r"(?m)^nextjs  \[preset, frontmatter\]  https://nextjs\.org/docs/llms-full\.txt$")

    def test_user_profile_replaces_the_preset_of_the_same_name(self):
        user = self.config / "llms-docs" / "sources.json"
        user.parent.mkdir(parents=True)
        user.write_text(json.dumps({"sources": {"zod": {"url": "https://mirror.example/llms-full.txt", "split": "h1"}}}),
                        encoding="utf-8")
        code, out, _ = _loader.run_cli(generic, ["parse-llms-txt.py", "sources"])
        self.assertEqual(code, 0)
        self.assertIn("zod  [user, h1]  https://mirror.example/llms-full.txt", out)
        self.assertIn("nextjs  [preset,", out)

    def test_explicit_missing_sources_file_is_an_error(self):
        code, _out, err = _loader.run_cli(generic, ["parse-llms-txt.py", "sources", "--sources-file", "/nonexistent/s.json"])
        self.assertEqual(code, 1)
        self.assertIn("/nonexistent/s.json", err)
        with mock.patch.dict(os.environ, {generic.SOURCES_ENV: "/nonexistent/env.json"}):
            code, _out, err = _loader.run_cli(generic, ["parse-llms-txt.py", "sources"])
        self.assertEqual(code, 1)
        self.assertIn("/nonexistent/env.json", err)

    def test_explicit_file_at_the_default_path_must_exist(self):
        default = str(self.config / "llms-docs" / "sources.json")  # absent
        code, _out, err = _loader.run_cli(generic, ["parse-llms-txt.py", "sources", "--sources-file", default])
        self.assertEqual(code, 1)
        self.assertIn(default, err)

    def test_hint_keeps_a_sources_file_given_by_env(self):
        # the env var names the file; the hint must carry it as --sources-file,
        # since a later shell without the env var would resolve "zod" to the preset
        user = self.config / "user.json"
        user.write_text(json.dumps({"sources": {"zod": {"url": "https://mirror.example/llms-full.txt", "split": "h1"}}}),
                        encoding="utf-8")
        corpus = self.config / "zod.txt"
        corpus.write_text(H1_NO_URL, encoding="utf-8")
        with mock.patch.dict(os.environ, {generic.SOURCES_ENV: str(user)}):
            code, out, err = _loader.run_cli(
                generic, ["parse-llms-txt.py", "sections", "schemas", "--source", "zod", "--file", str(corpus)])
        self.assertEqual(code, 0, err)
        hint = out.strip().splitlines()[-1]
        self.assertIn(f"--sources-file {user}", hint)
        # without an explicit file the hint stays short
        code, out, _ = _loader.run_cli(
            generic, ["parse-llms-txt.py", "sections", "schemas", "--source", "zod", "--file", str(corpus)])
        self.assertEqual(code, 0)
        self.assertNotIn("--sources-file", out.strip().splitlines()[-1])

    def test_every_preset_is_valid_and_https(self):
        with open(generic.PRESETS_FILE, encoding="utf-8") as f:
            raw = json.load(f)["sources"]
        presets = generic._read_sources_file(generic.PRESETS_FILE)
        self.assertEqual(set(presets), set(raw))
        # these sites have no llms-full.txt (404): their llms.txt is the whole
        # text, so these presets point at an llms.txt
        whole_text_llms_txt = {"agent-plugins", "gemini-cli", "kilo-code"}
        for name, p in presets.items():
            with self.subTest(name):
                if p.get("members"):
                    # an alias of other presets for ``search`` (``claude``):
                    # it fetches nothing itself
                    self.assertIsNone(p["url"])
                    self.assertTrue(set(p["members"]) <= set(presets) - {name}, p["members"])
                    self.assertFalse(any(presets[m].get("members") for m in p["members"]))
                    self.assertTrue(p["description"])
                    continue
                if p["body"] == "fetch":
                    # no llms-full.txt: the llms.txt lists every page, each
                    # fetched on its own (Firebase)
                    self.assertIsNone(p["url"])
                    self.assertTrue(p["index_url"].startswith("https://"), p["index_url"])
                    self.assertTrue(p["index_url"].endswith("/llms.txt"), p["index_url"])
                    self.assertTrue(p["description"])
                    continue
                self.assertTrue(p["url"].startswith("https://"), p["url"])
                tail = "/llms.txt" if name in whole_text_llms_txt else "/llms-full.txt"
                self.assertTrue(p["url"].endswith(tail), p["url"])
                if name in whole_text_llms_txt:
                    # the url already is the llms.txt; an index_url would only
                    # point at the same file again
                    self.assertIsNone(p["index_url"])
                self.assertTrue(p["description"])

    def test_a_preset_index_url_is_the_llms_txt_next_to_its_llms_full_txt(self):
        # index_url joins page URLs by title, so it must be the llms.txt of the
        # same docs set as url: not a site root (a 2-level index), not another
        # host. A site that moves is easy to half-update, and an old host that
        # redirects hides it.
        presets = generic._read_sources_file(generic.PRESETS_FILE)
        # A body "fetch" preset has no url (its index_url is checked in
        # test_every_preset_is_valid_and_https).
        with_index = {name: p for name, p in presets.items()
                      if p.get("index_url") and p["body"] != "fetch"}
        self.assertTrue(with_index)
        for name, p in with_index.items():
            with self.subTest(name):
                self.assertTrue(p["index_url"].endswith("/llms.txt"), p["index_url"])
                self.assertEqual(p["index_url"].rsplit("/", 1)[0], p["url"].rsplit("/", 1)[0])

    def test_browser_rendering_preset_follows_the_product_to_browser_run(self):
        # The product was renamed and /browser-rendering/llms.txt redirects to
        # /browser-run/. The old llms-full.txt is still served, but it is an
        # older snapshot (47 pages, no URL inside the pages), so the preset
        # (whose name users already use) must read the new location. The new
        # file carries a URL in every page that has one, so it needs no
        # index_url (an old one left behind would be a 301 to keep checking).
        p = generic._read_sources_file(generic.PRESETS_FILE)["cloudflare-browser-rendering"]
        self.assertEqual(p["url"], "https://developers.cloudflare.com/browser-run/llms-full.txt")
        self.assertIsNone(p["index_url"])
        # the current template carries each page's own URL
        docs = generic.split_documents(_lines(CLOUDFLARE_LIKE), p)
        self.assertEqual(docs[0]["url"], "https://example.com/product/index.md")

    def test_nextjs_vite_vitest_and_vercel_presets_have_no_index_url(self):
        # An index_url was weighed for these four, for the page-count warning
        # (0.49.0), and left out. Measured 2026-11-17; before adding one, measure
        # again as docs/generic-llms-txt-source.md ("2026-11-17 実測: llms.txt を
        # index_url にできるか") does, since the sites may change:
        # - nextjs: /docs/llms.txt lists 299 of the 474 pages (the Pages Router's
        #   167 are in /docs/pages/llms.txt), so the warning fires only below 150
        #   pages, and every command would fetch the index for it
        # - vite, vitest: every link of their llms.txt is relative, and the index
        #   is read for absolute URLs only (0 entries)
        # - vercel: /docs/llms.txt is a 308 to /llms.txt, the index of the whole site
        presets = generic._read_sources_file(generic.PRESETS_FILE)
        for name in ("nextjs", "vite", "vitest", "vercel"):
            with self.subTest(name):
                self.assertIn(name, presets)
                self.assertIsNone(presets[name]["index_url"])

    def test_readme_host_list_matches_the_presets(self):
        # The README lists every host the presets fetch from (one per line in
        # a text block); the root README's Privacy table points at it, so a
        # preset added or moved without the list misleads whoever decides the
        # network egress.
        from urllib.parse import urlsplit
        readme = Path(generic.PRESETS_FILE).parents[1] / "README.md"
        text = readme.read_text(encoding="utf-8")
        m = re.search(r"\*\*取得先のホスト\*\*(?:(?!```).)*```text\n(.*?)```", text, re.S)
        self.assertIsNotNone(m, "README lost the machine-readable host list")
        listed = [line.strip() for line in m.group(1).splitlines() if line.strip()]
        self.assertEqual(len(listed), len(set(listed)), "a host is listed twice")
        with open(generic.PRESETS_FILE, encoding="utf-8") as f:
            raw = json.load(f)["sources"]
        fetched = set()
        for p in raw.values():
            for key in ("url", "index_url"):
                if p.get(key):
                    fetched.add(urlsplit(p[key]).hostname)
        self.assertTrue(fetched)
        self.assertEqual(fetched - set(listed), set(), "hosts the presets fetch from but the README omits")
        self.assertEqual(set(listed) - fetched, set(), "hosts the README lists but no preset fetches from")

    def test_readme_presets_table_has_a_row_for_every_preset(self):
        # the table of the bundled presets names each in its first column;
        # the Cloudflare products share one row that lists them in the second
        readme = Path(generic.PRESETS_FILE).parents[1] / "README.md"
        table = readme.read_text(encoding="utf-8").split("### 同梱 presets", 1)[1].split("\n\n|", 1)[1]
        table = "|" + table.split("\n\n", 1)[0]
        named = set()
        for row in table.splitlines()[2:]:
            first, second = row.split(" | ")[:2]
            names = set(re.findall(r"`([a-z0-9<>-]+)`", first))
            if "cloudflare-<製品>" in first:
                names |= {f"cloudflare-{p}" for p in re.findall(r"`([a-z0-9-]+)`", second)}
            named |= names
        with open(generic.PRESETS_FILE, encoding="utf-8") as f:
            raw = json.load(f)["sources"]
        # ``claude`` (the alias of the two Claude presets) is told in their row
        self.assertEqual(set(raw) - named - {"claude"}, set(), "a preset with no row in the README")
        self.assertEqual({n for n in named if "<" not in n} - set(raw), set(), "a row for a preset that is gone")

    def test_nextjs_preset_does_not_cut_a_page_at_a_titled_block_without_url(self):
        # a YAML example in the prose (outside a code fence) that has a title
        # but no url is not a page; the preset's pages all carry a url
        text = (
            '---\ntitle: First\nurl: "https://example.com/docs/first"\n---\n\n# First\n\n'
            "Config looks like this:\n\n---\ntitle: Example without url\ndescription: sample\n---\n\n"
            "still the first page\n\n"
            '---\ntitle: Second\nurl: "https://example.com/docs/second"\n---\n\n# Second\n\nBody.\n'
        )
        docs = generic.split_documents(_lines(text), generic._read_sources_file(generic.PRESETS_FILE)["nextjs"])
        self.assertEqual([d["title"] for d in docs], ["First", "Second"])
        self.assertEqual([d["url"] for d in docs],
                         ["https://example.com/docs/first", "https://example.com/docs/second"])
        self.assertIn("still the first page\n", docs[0]["body_lines"])

    def test_preset_shapes_split_their_fixtures(self):
        # one fixture per shape, read through the shipped preset
        presets = generic._read_sources_file(generic.PRESETS_FILE)
        cases = {
            "nextjs": (FRONTMATTER_TITLE, ["Getting Started", "Install"]),
            "drizzle": (LINE_SOURCE, ["Page A", "b"]),
            "zod": (H1_NO_URL, ["Site", "Schemas", "Errors"]),
            "hono": (H1_BANNER, ["Site", "Routing"]),
            "cloudflare-d1": (CLOUDFLARE_LIKE, ["Product", "Getting started"]),
            "bun": (MINTLIFY, ["Bytecode Caching", "CSS"]),
            "vercel": (VERCEL_LIKE, ["Access tokens", "Forbidden properties"]),
            "codex": (CODEX_LIKE, ["Site — full documentation", "Agent approvals", "Config basics"]),
        }
        for name, (text, titles) in cases.items():
            with self.subTest(name):
                docs = generic.split_documents(_lines(text), presets[name])
                self.assertEqual([d["title"] for d in docs], titles)
        old_template = (
            "---\ntitle: Old\n---\n\n[Skip to content](#%5Ftop) \n\nWas this helpful?\n\nYesNo\n\n"
            "[ Edit page ](https://github.com/example/edit/x.mdx) [ Report issue ](https://example.com)\n\nCopy page\n\n"
            "# Old\n\nBody text.\n\n```sh\nCopy page\n```\n"
        )
        body = "".join(generic.split_documents(_lines(old_template), presets["cloudflare-browser-rendering"])[0]["body_lines"])
        for noise in ("Skip to content", "Was this helpful", "YesNo", "Edit page"):
            self.assertNotIn(noise, body)
        self.assertIn("```sh\nCopy page\n```", body)  # inside a fence: content
        self.assertEqual(body.count("Copy page"), 1)
        cf = generic.split_documents(_lines(CLOUDFLARE_LIKE), presets["cloudflare-workers"])
        self.assertEqual(cf[0]["url"], "https://example.com/product/index.md")
        self.assertFalse(any(re.match(r"^Last updated", line) for line in cf[0]["body_lines"]))


INDEX = """\
# Site

- [Schemas](https://example.com/docs/schemas): Defining schemas
- [**Errors**](https://example.com/docs/errors)
- [Site](https://example.com/a)
- [Site](https://example.com/b)
- [Basic Auth](https://example.com/docs/basic-auth)
"""

# a site root whose llms.txt mostly links one llms.txt per product (a 2-level
# index), plus a learning-track page that is a page after all
TWO_LEVEL_INDEX = """\
# Example Developers

> Each product below links to its own llms.txt.

## Documentation sets
- [Sign in with Example](https://example.com/siwc/llms.txt): Quickstart and integration.
- [Example API guides](https://example.com/api/llms.txt): Guides and endpoint reference.

## Learning tracks
- [Model optimization](https://example.com/tracks/model-optimization.md): Fine-tune and optimize models.
"""


class UserFileProblemsForPresetsTest(unittest.TestCase):
    """A problem in the user's ``sources.json`` stops only what reads it.

    Every cell of (state of the user's file) x (``--source`` is a bundled
    preset / a name only the user's file defines). With a preset, a problem
    the preset's profiles do not have is one ``WARNING`` line and the run goes
    on; a user profile that replaces the preset is used, with one ``WARNING``
    naming the file. A user name, and a broken redefinition of the preset,
    stop with ``Error`` as before. ``sources`` (the listing) stays strict.
    """

    PRESET = "zod"
    MINE = {"url": "https://example.com/llms-full.txt", "split": "h1"}
    BAD = {"url": "https://example.com/llms-full.txt"}  # no split: invalid

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)
        env = {k: v for k, v in os.environ.items() if k != generic.SOURCES_ENV}
        env["XDG_CONFIG_HOME"] = str(self.dir / "config")  # no default file
        self._env = mock.patch.dict(os.environ, env, clear=True)
        self._env.start()
        self.corpus = self.dir / "corpus.txt"
        self.corpus.write_text(H1_NO_URL, encoding="utf-8")
        raw = json.loads(Path(generic.PRESETS_FILE).read_text(encoding="utf-8"))["sources"][self.PRESET]
        self.same_as_preset = {k: v for k, v in raw.items() if k not in generic._PRESET_ONLY_KEYS}
        self.baseline = self._baseline()

    def tearDown(self):
        self._env.stop()
        self._tmp.cleanup()

    def user_file(self, content) -> str:
        path = self.dir / "user.json"
        path.write_text(content if isinstance(content, str) else json.dumps(content), encoding="utf-8")
        return str(path)

    def run_sections(self, source: str, sources_file: str | None = None) -> tuple[int, str, str]:
        argv = ["parse-llms-txt.py", "sections", "0", "--source", source, "--file", str(self.corpus)]
        if sources_file is not None:
            argv += ["--sources-file", sources_file]
        try:
            return _loader.run_cli(generic, argv)
        except Exception as e:  # a crash is a failure of the cell, not an error of the run
            self.fail(f"{argv} crashed: {e!r}")

    def warnings(self, err: str) -> list[str]:
        return [line for line in err.splitlines() if line.startswith("WARNING: ")]

    def _baseline(self) -> str:
        code, out, err = self.run_sections(self.PRESET)
        self.assertEqual((code, err), (0, ""))
        return out

    def assert_preset_runs(self, sources_file, *needles, warned=True):
        """The preset's own output, and one WARNING carrying *needles*."""
        code, out, err = self.run_sections(self.PRESET, sources_file)
        self.assertEqual(code, 0, err)
        # the Next: lines carry an explicit --sources-file; the rest is the preset's
        self.assertEqual(re.sub(r" --sources-file \S+", "", out), self.baseline)
        if not warned:
            self.assertEqual(err, "")
            return
        self.assertEqual(len(self.warnings(err)), 1, err)
        self.assertEqual(err.count("\n"), 1, err)
        for needle in needles:
            self.assertIn(needle, err)

    def assert_error(self, source, sources_file, *needles):
        code, out, err = self.run_sections(source, sources_file)
        self.assertEqual(code, 1, (out, err))
        self.assertEqual(out, "")
        self.assertTrue(err.startswith("Error: "), err)
        self.assertEqual(self.warnings(err), [])
        for needle in needles:
            self.assertIn(needle, err)

    # -- no file ------------------------------------------------------------

    def test_no_file_at_the_default_path(self):
        self.assert_preset_runs(None, warned=False)
        self.assert_error("mine", None, "unknown --source 'mine'")

    def test_no_file_at_an_explicit_path(self):
        missing = str(self.dir / "absent.json")
        self.assert_preset_runs(missing, missing, "no sources file", f"--source {self.PRESET}")
        self.assert_error("mine", missing, "no sources file", missing)
        with mock.patch.dict(os.environ, {generic.SOURCES_ENV: missing}):
            self.assert_preset_runs(None, missing, "no sources file")

    # -- a good file --------------------------------------------------------

    def test_good_file_without_the_preset(self):
        path = self.user_file({"sources": {"mine": self.MINE}})
        self.assert_preset_runs(path, warned=False)
        code, out, err = self.run_sections("mine", path)
        self.assertEqual((code, err), (0, ""))
        self.assertIn("--source mine", out)

    # -- a broken file ------------------------------------------------------

    def test_file_that_is_not_json(self):
        path = self.user_file("{")
        self.assert_preset_runs(path, path, "cannot read as JSON", "the file is not used")
        self.assert_error("mine", path, path, "cannot read as JSON")

    def test_file_of_another_shape(self):
        for label, content in {"sources not an object": {"sources": []},
                               "not an object": [1]}.items():
            with self.subTest(label):
                path = self.user_file(content)
                self.assert_preset_runs(path, path, "top level must be")
                self.assert_error("mine", path, "top level must be")

    def test_another_profile_is_invalid(self):
        path = self.user_file({"sources": {"mine": self.MINE, "foo": self.BAD}})
        self.assert_preset_runs(path, path, "sources.foo.split", "left out")
        self.assert_error("mine", path, path, "sources.foo.split")

    def test_two_invalid_profiles_are_one_line(self):
        path = self.user_file({"sources": {"foo": self.BAD, "bar": self.BAD}})
        self.assert_preset_runs(path, "sources.foo.split", "and 1 more")

    def test_an_unknown_top_level_key(self):
        path = self.user_file({"sources": {"mine": self.MINE}, "extra": 1})
        self.assert_preset_runs(path, "unknown top-level keys: extra")
        self.assert_error("mine", path, "unknown top-level keys: extra")

    def test_a_nested_alias_the_preset_does_not_read(self):
        path = self.user_file({"sources": {"pair": {"members": ["claude", "mine"]}, "mine": self.MINE}})
        self.assert_preset_runs(path, "sources.pair.members names 'claude'")
        self.assert_error("pair", path, "sources.pair.members names 'claude'")
        sources, _err = self.load({"sources": {"pair": {"members": ["claude", "mine"]}, "mine": self.MINE}},
                                  self.PRESET)
        self.assertIsNotNone(sources)
        self.assertNotIn("pair", sources)  # left out, not kept half-checked
        self.assertIn("mine", sources)

    # -- the preset redefined ----------------------------------------------

    def test_the_preset_replaced_by_a_good_profile(self):
        path = self.user_file({"sources": {self.PRESET: self.same_as_preset, "mine": self.MINE}})
        self.assert_preset_runs(path, f"sources.{self.PRESET} from {path}", "replaces the bundled preset")
        # a user name does not read the replaced preset: no warning
        code, _out, err = self.run_sections("mine", path)
        self.assertEqual((code, err), (0, ""))

    def test_the_preset_replaced_by_an_invalid_profile(self):
        path = self.user_file({"sources": {self.PRESET: self.BAD, "mine": self.MINE}})
        self.assert_error(self.PRESET, path, path, f"sources.{self.PRESET}.split")
        self.assert_error("mine", path, path, f"sources.{self.PRESET}.split")

    def test_the_preset_replaced_by_a_nested_alias(self):
        path = self.user_file({"sources": {self.PRESET: {"members": ["claude", "nextjs"]}}})
        self.assert_error(self.PRESET, path, f"sources.{self.PRESET}.members names 'claude'")

    # -- an alias preset reads its members ----------------------------------

    def load(self, content, want):
        """``(sources, stderr)`` of ``load_sources``, or ``(None, stderr)`` when it exits."""
        path = self.user_file(content)
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            try:
                return generic.load_sources(path, explicit=True, want=want), err.getvalue()
            except SystemExit:
                return None, err.getvalue()

    def test_an_alias_preset_and_its_members(self):
        member = {k: v for k, v in json.loads(Path(generic.PRESETS_FILE).read_text(encoding="utf-8"))
                  ["sources"]["claude-code"].items() if k not in generic._PRESET_ONLY_KEYS}
        sources, err = self.load({"sources": {"claude-code": self.BAD}}, "claude")
        self.assertIsNone(sources)
        self.assertIn("sources.claude-code.split", err)
        sources, err = self.load({"sources": {"claude-code": member}}, "claude")
        self.assertIsNotNone(sources, err)
        self.assertEqual(sources["claude-code"]["origin"], str(self.dir / "user.json"))
        self.assertEqual(len(self.warnings(err)), 1, err)
        self.assertIn("--source claude reads sources.claude-code from", err)
        sources, err = self.load({"sources": {"foo": self.BAD}}, "claude")
        self.assertIsNotNone(sources, err)
        self.assertEqual(sources["claude-code"]["origin"], generic.PRESETS_FILE)
        self.assertNotIn("foo", sources)
        self.assertEqual(len(self.warnings(err)), 1, err)
        # the user's alias of the preset's name reads the members it lists
        sources, err = self.load({"sources": {"claude": {"members": ["claude-code", "mine"]},
                                              "mine": self.BAD}}, "claude")
        self.assertIsNone(sources)
        self.assertIn("sources.mine.split", err)
        # a user-only member is not reported as replacing a bundled preset
        sources, err = self.load({"sources": {"claude": {"members": ["claude-code", "mine"]},
                                              "mine": self.MINE}}, "claude")
        self.assertIsNotNone(sources, err)
        self.assertEqual(len(self.warnings(err)), 1, err)
        self.assertIn("sources.claude from", err)
        self.assertNotIn("sources.mine", err)

    # -- the listing stays strict ------------------------------------------

    def test_the_listing_stops_on_any_problem(self):
        for label, content in {"not json": "{", "another profile": {"sources": {"foo": self.BAD}},
                               "preset replaced": {"sources": {self.PRESET: self.BAD}}}.items():
            with self.subTest(label):
                path = self.user_file(content)
                code, _out, err = _loader.run_cli(generic, ["parse-llms-txt.py", "sources", "--sources-file", path])
                self.assertEqual(code, 1)
                self.assertTrue(err.startswith(f"Error: {path}: "), err)
        path = self.user_file({"sources": {self.PRESET: self.same_as_preset}})
        code, out, err = _loader.run_cli(generic, ["parse-llms-txt.py", "sources", "--sources-file", path])
        self.assertEqual((code, err), (0, ""))
        self.assertIn(f"{self.PRESET}  [user, h1]", out)


class IndexJoinTest(unittest.TestCase):
    """index_url: page URLs from llms.txt by exact title."""

    def docs(self):
        return generic.split_documents(_lines(H1_NO_URL + "\n# Basic Auth Middleware\n\nx\n"), _profile(split="h1"))

    def test_exact_unique_titles_get_urls(self):
        docs = self.docs()
        joined = generic.join_index_urls(docs, _lines(INDEX))
        urls = {d["title"]: d["url"] for d in docs}
        self.assertEqual(urls["Schemas"], "https://example.com/docs/schemas")
        self.assertEqual(urls["Errors"], "https://example.com/docs/errors")  # ** marks ignored
        self.assertEqual(urls["Site"], "")  # two entries share the title: no guess
        self.assertEqual(urls["Basic Auth Middleware"], "")  # near match is not a match
        self.assertEqual(joined, 2)

    def test_a_page_that_has_a_url_keeps_it(self):
        docs = self.docs()
        docs[1]["url"] = "https://example.com/own"
        generic.join_index_urls(docs, _lines(INDEX))
        self.assertEqual(docs[1]["url"], "https://example.com/own")

    def test_a_title_shared_by_two_pages_gets_no_url(self):
        # Zod: the site banner and the packages/zod page are both "Zod"
        index = _lines("- [Zod](https://zod.dev/packages/zod): The zod package\n")
        corpus = "# Zod\n\nZod is a TypeScript-first schema library.\n\n# Zod\n\nThe zod package.\n"
        docs = generic.split_documents(_lines(corpus), _profile(split="h1"))
        self.assertEqual(generic.join_index_urls(docs, index), 0)
        self.assertEqual([d["url"] for d in docs], ["", ""])
        # one of the two already has a URL: the index entry may be that page's
        docs[0]["url"] = "https://zod.dev/"
        self.assertEqual(generic.join_index_urls(docs, index), 0)
        self.assertEqual(docs[1]["url"], "")

    # Cut from the real zod llms.txt (2026-10-04): every page entry is followed
    # by entries for its sections (``?id=<slug>``), and a section can share
    # a page's title (Codecs, Ecosystem, Versioning).
    ZOD_INDEX_CUT = (
        "- [Defining schemas](https://zod.dev/api): Complete API reference\n"
        "- [Codecs](https://zod.dev/api?id=codecs)\n"
        "- [Codecs](https://zod.dev/codecs): Bidirectional transformations with encode and decode\n"
        "- [Inverting codecs](https://zod.dev/codecs?id=inverting-codecs)\n"
        "- [Codecs](https://zod.dev/codecs?id=codecs)\n"
        "- [Ecosystem](https://zod.dev/ecosystem): Overview of the Zod ecosystem\n"
        "- [Ecosystem](https://zod.dev/?id=ecosystem)\n"
        "- [Versioning](https://zod.dev/v4?id=versioning)\n"
        "- [Versioning](https://zod.dev/v4/versioning): Versioning strategy\n"
        "- [Versioning](https://zod.dev/v4/versioning?id=versioning)\n"
    )

    def join_titles(self, titles: list, index_text: str) -> dict:
        corpus = "".join(f"# {t}\n\nBody of {t}.\n\n" for t in titles)
        docs = generic.split_documents(_lines(corpus), _profile(split="h1"))
        generic.join_index_urls(docs, _lines(index_text))
        return {d["title"]: d["url"] for d in docs}

    def test_page_entry_wins_over_section_anchor_entries(self):
        got = self.join_titles(["Defining schemas", "Codecs", "Ecosystem", "Versioning"], self.ZOD_INDEX_CUT)
        self.assertEqual(got, {
            "Defining schemas": "https://zod.dev/api",
            "Codecs": "https://zod.dev/codecs",
            "Ecosystem": "https://zod.dev/ecosystem",
            "Versioning": "https://zod.dev/v4/versioning",
        })

    # (index entries for one title, expected URL). A page entry is a URL with
    # neither ? nor #: exactly one of them wins over any anchors; none or two
    # or more keeps the old rule (one candidate: used; several: no guess).
    SECTION_CASES = {
        "query anchor only, alone": (["https://e.com/a?id=x"], "https://e.com/a?id=x"),
        "fragment anchor only, alone": (["https://e.com/a#x"], "https://e.com/a#x"),
        "two query anchors only": (["https://e.com/a?id=x", "https://e.com/b?id=x"], ""),
        "query and fragment anchors only": (["https://e.com/a?id=x", "https://e.com/a#x"], ""),
        "page plus query anchor": (["https://e.com/a", "https://e.com/a?id=x"], "https://e.com/a"),
        "page plus fragment anchor": (["https://e.com/a#x", "https://e.com/a"], "https://e.com/a"),
        "page plus bare question mark": (["https://e.com/a", "https://e.com/a?"], "https://e.com/a"),
        "page plus bare hash": (["https://e.com/a", "https://e.com/a#"], "https://e.com/a"),
        "two pages": (["https://e.com/a", "https://e.com/b"], ""),
        "two pages plus anchor": (["https://e.com/a", "https://e.com/b", "https://e.com/a?id=x"], ""),
    }

    def test_section_anchor_entries_only_when_exactly_one_page_entry(self):
        for label, (urls, expected) in self.SECTION_CASES.items():
            with self.subTest(label):
                index = "".join(f"- [Topic]({u})\n" for u in urls)
                self.assertEqual(self.join_titles(["Topic"], index)["Topic"], expected)

    def test_anchor_rule_does_not_cross_titles(self):
        # an anchor entry titled like another page's title does not give that
        # page a URL, and a page entry of one title does not settle another
        index = ("- [Alpha](https://e.com/alpha)\n- [Beta](https://e.com/alpha?id=beta)\n"
                 "- [Beta](https://e.com/beta?id=beta)\n")
        got = self.join_titles(["Alpha", "Beta"], index)
        self.assertEqual(got, {"Alpha": "https://e.com/alpha", "Beta": ""})

    def test_page_entry_still_needs_a_single_page_with_that_title(self):
        docs = generic.split_documents(_lines("# Codecs\n\nx\n\n# Codecs\n\ny\n"), _profile(split="h1"))
        self.assertEqual(generic.join_index_urls(docs, _lines(self.ZOD_INDEX_CUT)), 0)

    def test_cli_shows_the_page_url_for_a_title_that_has_section_entries(self):
        with tempfile.TemporaryDirectory() as tmp:
            sources = Path(tmp, "s.json")
            sources.write_text(json.dumps({"sources": {"site": {
                "url": "https://example.com/llms-full.txt", "split": "h1",
                "index_url": "https://example.com/llms.txt"}}}), encoding="utf-8")
            corpus = Path(tmp, "full.txt")
            corpus.write_text("# Codecs\n\nBody.\n\n# Ecosystem\n\nBody.\n", encoding="utf-8")
            index = Path(tmp, "llms.txt")
            index.write_text(self.ZOD_INDEX_CUT, encoding="utf-8")
            code, out, err = _loader.run_cli(generic, [
                "parse-llms-txt.py", "fetch-index", "--source", "site", "--sources-file", str(sources),
                "--cache-dir", tmp, "--file", str(corpus), "--index-file", str(index)])
        self.assertEqual(code, 0, err)
        self.assertIn("    URL: https://zod.dev/codecs\n", out)
        self.assertIn("    URL: https://zod.dev/ecosystem\n", out)
        self.assertNotIn("?id=", out)

    # Entries that link an llms.txt-family file (another index, a full-text
    # export) are not pages: a page of the same title must not get that URL.
    INDEX_FILES = {
        "Per-product index": "https://example.com/siwc/llms.txt",
        "Full-text export": "https://example.com/docs/llms-full.txt",
        "Small export": "https://example.com/llms-small.txt",
        "Context export": "https://example.com/llms-ctx-full.txt",
        "Upper case": "https://example.com/docs/LLMS.TXT",
        "With query": "https://example.com/docs/llms.txt?lang=en",
        "With fragment": "https://example.com/docs/llms.txt#top",
        "Trailing slash": "https://example.com/docs/llms.txt/",
    }
    # URLs that only look like an index file are pages and keep joining
    PAGES_LIKE_INDEX_FILES = {
        "Markdown twin": "https://example.com/docs/llms.txt.md",
        "Other file name": "https://example.com/docs/not-llms.txt",
        "No extension": "https://example.com/docs/llms",
        "Directory": "https://example.com/llms.txt/intro",
        "Host only": "https://llms.txt",
    }

    def join_by_title(self, url_by_title: dict) -> dict:
        """Join an index of one entry per title against one page per title."""
        index = _lines("".join(f"- [{title}]({url})\n" for title, url in url_by_title.items()))
        corpus = "".join(f"# {title}\n\nBody of {title}.\n\n" for title in url_by_title)
        docs = generic.split_documents(_lines(corpus), _profile(split="h1"))
        generic.join_index_urls(docs, index)
        return {d["title"]: d["url"] for d in docs}

    def test_entries_linking_an_llms_txt_file_are_not_pages(self):
        got = self.join_by_title(self.INDEX_FILES)
        for title in self.INDEX_FILES:
            with self.subTest(title):
                self.assertEqual(got[title], "")

    def test_urls_that_only_look_like_an_index_file_still_join(self):
        got = self.join_by_title(self.PAGES_LIKE_INDEX_FILES)
        for title, url in self.PAGES_LIKE_INDEX_FILES.items():
            with self.subTest(title):
                self.assertEqual(got[title], url)

    def test_two_level_index_gives_no_llms_txt_url(self):
        # index_url pointed at a site root whose llms.txt links other llms.txt
        # files: no page gets one of those URLs. A learning-track entry that
        # shares a title with a page still joins; that cannot be told apart
        # from a real match, which is why the README says not to use a
        # 2-level index as index_url.
        corpus = "# Sign in with Example\n\nx\n\n# Example API guides\n\nx\n\n# Model optimization\n\nx\n"
        docs = generic.split_documents(_lines(corpus), _profile(split="h1"))
        joined = generic.join_index_urls(docs, _lines(TWO_LEVEL_INDEX))
        self.assertEqual({d["title"]: d["url"] for d in docs}, {
            "Sign in with Example": "",
            "Example API guides": "",
            "Model optimization": "https://example.com/tracks/model-optimization.md",
        })
        self.assertEqual(joined, 1)

    def test_an_index_file_entry_does_not_make_a_page_title_ambiguous(self):
        # the entry for the guide's own llms.txt is not a second candidate for
        # the page "Guide": the page entry is the only one left
        index = _lines(
            "- [Guide](https://example.com/guide/llms.txt): the guide's own index\n"
            "- [Guide](https://example.com/docs/guide.md): the guide page\n"
        )
        docs = generic.split_documents(_lines("# Guide\n\nx\n"), _profile(split="h1"))
        self.assertEqual(generic.join_index_urls(docs, index), 1)
        self.assertEqual(docs[0]["url"], "https://example.com/docs/guide.md")

    def cli(self, *extra, env=None):
        with tempfile.TemporaryDirectory() as tmp:
            sources = Path(tmp, "s.json")
            sources.write_text(json.dumps({"sources": {"site": {
                "url": "https://example.com/llms-full.txt", "split": "h1",
                "index_url": "https://example.com/llms.txt"}}}), encoding="utf-8")
            corpus = Path(tmp, "full.txt")
            corpus.write_text(H1_NO_URL, encoding="utf-8")
            index = Path(tmp, "llms.txt")
            index.write_text(INDEX, encoding="utf-8")
            argv = ["parse-llms-txt.py", "fetch-index", "--source", "site", "--sources-file", str(sources),
                    "--cache-dir", tmp]
            argv += [a.replace("{corpus}", str(corpus)).replace("{index}", str(index)) for a in extra]
            return _loader.run_cli(generic, argv)

    def test_local_corpus_without_index_file_does_not_fetch(self):
        with mock.patch.object(generic, "fetch_url", side_effect=AssertionError("fetched")):
            code, out, err = self.cli("--file", "{corpus}")
        self.assertEqual(code, 0, err)
        self.assertNotIn("URL:", out)

    def test_index_file_gives_urls_and_stays_in_the_hint(self):
        code, out, err = self.cli("--file", "{corpus}", "--index-file", "{index}")
        self.assertEqual(code, 0, err)
        self.assertIn("    URL: https://example.com/docs/schemas", out)
        self.assertIn("--index-file", out.strip().splitlines()[-1])

    def test_failed_index_fetch_only_warns(self):
        def fake_fetch(url, cache_path, **kw):
            if url.endswith("/llms.txt"):
                raise generic.FetchError(url, OSError("down"))
            Path(cache_path).write_text(H1_NO_URL, encoding="utf-8")
            return cache_path
        with mock.patch.object(generic, "fetch_url", side_effect=fake_fetch):
            code, out, err = self.cli()
        self.assertEqual(code, 0, err)
        self.assertIn("WARNING", err)
        self.assertIn("documents total", out)


class CacheIdentityTest(unittest.TestCase):
    def test_cache_file_depends_on_the_url(self):
        a = generic._validate_profile("s", "site", {"url": "https://a.example/llms-full.txt", "split": "h1"})
        b = generic._validate_profile("s", "site", {"url": "https://b.example/llms-full.txt", "split": "h1"})
        self.assertNotEqual(generic._cache_path("/c", a), generic._cache_path("/c", b))
        self.assertTrue(generic._cache_path("/c", a).startswith("/c/generic-site-"))


class CliTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        tmp = Path(self._tmp.name)
        self.sources = tmp / "sources.json"
        self.sources.write_text(json.dumps({"sources": {
            "fm": {"url": "https://example.com/llms-full.txt", "split": "frontmatter", "page_url": "frontmatter:url"},
            "plain": {"url": "https://example.com/llms-full.txt", "split": "h1"},
        }}), encoding="utf-8")
        self.fm_file = tmp / "fm.txt"
        self.fm_file.write_text(FRONTMATTER_TITLE, encoding="utf-8")
        self.h1_file = tmp / "h1.txt"
        self.h1_file.write_text(H1_NO_URL, encoding="utf-8")

    def tearDown(self):
        self._tmp.cleanup()

    def run_cmd(self, *argv) -> tuple[int, str, str]:
        return _loader.run_cli(generic, ["parse-llms-txt.py", *argv, "--sources-file", str(self.sources)])

    def test_hints_keep_source_and_corpus(self):
        code, out, _ = self.run_cmd("sections", "install", "--source", "fm", "--file", str(self.fm_file))
        self.assertEqual(code, 0)
        hint = out.strip().splitlines()[-1]
        self.assertIn("--source fm", hint)
        self.assertIn("--sources-file", hint)
        self.assertIn("--file", hint)
        self.assertIn("URL: https://example.com/docs/install", out)

    def test_every_subcommand_labels_the_page_url_URL(self):
        # the label is the same everywhere (README / SKILL name it ``URL:``);
        # fetch-index / search-index / search / search-content / sections
        for argv in (("fetch-index",), ("search-index", "install"), ("search", "requirements"),
                     ("search-content", "requirements"), ("sections", "install")):
            with self.subTest(argv=argv):
                code, out, err = self.run_cmd(*argv, "--source", "fm", "--file", str(self.fm_file))
                self.assertEqual(code, 0, err)
                self.assertRegex(out, r"(?m)^ +URL: https://example\.com/docs/install$")
                self.assertNotRegex(out, r"(?m)^\s*url:")

    def test_pages_without_url_print_no_url_lines(self):
        code, out, _ = self.run_cmd("content", "schemas", "--source", "plain", "--file", str(self.h1_file))
        self.assertEqual(code, 0)
        self.assertNotIn("# source:", out)
        self.assertNotIn("URL:", out)
        self.assertIn("## Strings", out)

    def test_search_finds_body_terms(self):
        code, out, _ = self.run_cmd("search", "requirements", "--source", "fm", "--file", str(self.fm_file))
        self.assertEqual(code, 0)
        self.assertIn("[1] Install", out)

    def test_unknown_source_lists_configured_ones(self):
        code, _out, err = self.run_cmd("fetch-index", "--source", "nope", "--file", str(self.fm_file))
        self.assertEqual(code, 1)
        configured = err.split("Configured:", 1)[1]
        self.assertIn(" fm,", configured)
        self.assertIn(" plain,", configured)
        self.assertIn(" nextjs,", configured)  # bundled presets are listed too


class RunCliParserMemoTest(unittest.TestCase):
    """``_loader.run_cli`` remembers the parser; a test that patches what the
    parser binds or prints still sees its patch."""

    def setUp(self):
        _loader.run_cli(generic, ["parse-llms-txt.py", "sources"])  # fills the memo, as an earlier test would

    def test_a_patched_command_is_the_one_that_runs(self):
        with mock.patch.object(generic, "cmd_sources") as cmd:
            _loader.run_cli(generic, ["parse-llms-txt.py", "sources"])
        cmd.assert_called_once()

    def test_a_patched_default_shows_in_help(self):
        with mock.patch.object(_common, "DEFAULT_MAX_SNIPPET_CHARS", 77):
            code, out, _err = _loader.run_cli(generic, ["parse-llms-txt.py", "search-content", "--help"])
        self.assertEqual(code, 0)
        self.assertRegex(out, r"default:\s+77\)")


if __name__ == "__main__":
    unittest.main()
