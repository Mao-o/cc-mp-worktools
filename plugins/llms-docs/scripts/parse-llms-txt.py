#!/usr/bin/env python3
"""Progressive loader for any site's ``llms-full.txt``, described by a profile.

The three dedicated loaders this replaced (``parse-claude-docs.py`` /
``parse-ai-sdk.py`` / ``parse-firebase.py``, removed in 0.48.0; the
``claude-code`` / ``claude-platform`` / ``ai-sdk`` / ``firebase`` presets read
the same docs) hard-coded one site each. This one reads the site from a
profile: the presets bundled in ``presets.json`` next to this script, overlaid
by the user's ``sources.json`` (a user profile replaces a preset of the same
name). It supports the page shapes seen in the wild (measured 2026-09-26 and
2026-10-03, see ``docs/generic-llms-txt-source.md``):

  split "h1"           one page per H1 outside code fences      (Zod / Hono / Agent Skills)
  split "frontmatter"  one page per YAML frontmatter block      (Next.js / Vite / Vitest /
                                                                 Cloudflare per-product files)
  split "line"         one page per line starting with a prefix (Drizzle: ``Source: <url>``)
  split "auto"         each of ``split_candidates`` splits the file; the one whose pages
                       carry the most URLs is used (a tie goes to the earlier one)

Subcommands mirror the other loaders (``fetch-index`` / ``search-index`` /
``search-content`` / ``search`` / ``sections`` / ``content``) plus ``sources``
to list the configured profiles. Every subcommand except ``sources`` requires
``--source <name>``.

Out of scope (use a dedicated loader or WebFetch): two-level indexes whose
``llms.txt`` only links to more ``llms.txt`` files (Cloudflare's root; its
per-product ``/<product>/llms-full.txt`` files are supported), sites that
publish one file per page without listing every page's absolute URL in
their ``llms.txt``. A site that does list them, with no ``llms-full.txt``
(Firebase), is read with ``body: "fetch"``: the ``llms.txt`` entries are the
pages, and each page is fetched from its entry's URL when a command needs
its body (see the per-page fetch engine below). Otherwise only the profile's ``url`` (the
``llms-full.txt``) and, when set, its ``index_url`` (the ``llms.txt``, used
to give URL-less pages a URL by exact title) are fetched. With ``rank_from:
"index"`` the ``llms.txt`` entries are what ``fetch-index`` / ``search-index``
/ ``search`` list and rank, joined to the pages by title or by URL
(``index_join``); ``fetch-index`` / ``search-index`` then never fetch the
``llms-full.txt`` (see ``_cached_docs``). A two-level index
is not a usable ``index_url`` either: its entries that link another
``llms.txt`` file are skipped, but a page that shares its title with an entry
for a page of another docs set still gets that entry's URL.
"""

import argparse
import concurrent.futures
import contextlib
import copy
import hashlib
import io
import json
import os
import re
import shlex
import sys
import threading
import urllib.error
from urllib.parse import urljoin, urlsplit

sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))

from _common import (  # noqa: E402
    FenceTracker,
    FetchError,
    LONG_SECTION_HITS,
    MAX_SNIPPET_HITS,
    NotTextError,
    _handle_fetch_failure,
    _load_fetch_meta,
    _meta_names_other_url,
    _norm,
    add_cache_dir_arg,
    add_heading_path_arg,
    add_include_changelog_priority_arg,
    add_max_age_arg,
    add_max_chars_arg,
    add_max_snippet_chars_arg,
    assert_parsed,
    build_unique_slugs,
    cached_if_fresh,
    check_join_rate,
    corpus_hint_args,
    die,
    die_ambiguous_page,
    die_index_out_of_range,
    fetch_url,
    full_corpus_extra_hits,
    group_index_variants,
    hint_command,
    is_low_priority,
    load_lines,
    next_hint,
    normalize_doc_url,
    page_cache_filename,
    note_other_candidates,
    parse_llms_index,
    parse_robots,
    prefer_lang_exact,
    query_terms,
    retry_for_page_ref,
    robots_allows,
    score_entry,
    search_content_in_body,
    search_content_rank_key,
    search_index_entries,
    search_rank_key,
    section_url_anchor,
    split_heading_id,
)
from _commands import (  # noqa: E402
    PageView,
    hit_candidates,
    print_entry,
    print_page_hits,
    print_search_result,
    render_content,
    render_next_content,
    render_sections,
    render_zero_hits,
)

SCRIPT = "parse-llms-txt.py"
USER_AGENT = "claude-code-llms-docs-generic/1.0"
SOURCES_ENV = "LLMS_DOCS_SOURCES_FILE"
README_HINT = "see plugins/llms-docs/README.md「任意の llms-full.txt を読む」"

# ---------------------------------------------------------------------------
# sources.json
# ---------------------------------------------------------------------------

# The name becomes part of the cache file name, so it is restricted to a
# plain slug (no path separators, no leading dot).
_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}$")
_SPLITS = ("h1", "frontmatter", "line")
_PROFILE_KEYS = {
    "url", "split", "frontmatter_key", "line_prefix", "page_url", "url_base", "description",
    "drop_lines", "skip_empty", "frontmatter_delimiter", "h1_needs_url", "index_url",
    "strip_trailing_headings", "min_heading_level", "protect_tables", "compact_pack",
    "untitled_warn_ratio", "label", "cache_name", "tags_key", "frontmatter_yaml_values",
    "split_candidates", "join_rate_guard", "page_ref_forms", "page_url_strip_suffix",
    "anchor_style", "show_overflow", "rank_from", "index_join", "index_group_variants",
    "link_annotations", "link_path_aliases", "members", "body", "page_cache_dir",
    "page_fetch_workers", "page_fetch_timeout", "search_content_warn_pages", "index_page_size",
    "list_page_urls", "index_heading_level", "heading_line_pattern", "url_prefix",
    "respect_robots", "search_content_needs_page_ref", "h3_only_keeps_full_search",
    "h3_keeps_h2_results",
}
# A profile with ``members`` is an alias of several sources for ``search``;
# it reads no file of its own, so it takes no other key but these.
_MEMBERS_PROFILE_KEYS = {"members", "description"}
# Keys accepted only from the bundled presets. ``cache_name`` drops the URL
# hash from the cache file name (to reuse the cache files of the dedicated
# loaders), so a user profile must not set it: a user entry that reuses a
# preset's name for another URL would otherwise read and overwrite the
# preset's cache file, and two corpora would share one file.
_PRESET_ONLY_KEYS = {"cache_name", "page_cache_dir"}
# ``body: "fetch"`` (a site with no llms-full.txt, such as Firebase): the
# llms.txt entries are the pages, and each page is fetched from its entry's
# URL on demand. Only these keys apply then; the others describe how an
# llms-full.txt is split and read.
_BODIES = ("full", "fetch")
_FETCH_PROFILE_KEYS = {
    "body", "index_url", "description", "label", "cache_name", "min_heading_level",
    "protect_tables", "compact_pack", "page_ref_forms", "page_url_strip_suffix", "anchor_style",
    "show_overflow", "rank_from", "index_group_variants", "page_cache_dir", "page_fetch_workers",
    "page_fetch_timeout", "search_content_warn_pages", "index_page_size", "index_heading_level",
    "drop_lines", "heading_line_pattern", "respect_robots", "search_content_needs_page_ref",
}
# Keys of the per-page fetch itself (only with body "fetch").
_FETCH_ONLY_KEYS = ("page_cache_dir", "page_fetch_workers", "page_fetch_timeout",
                    "search_content_warn_pages", "respect_robots", "search_content_needs_page_ref")
_MIN_HEADING_LEVELS = (1, 2)
# The deepest heading the index reads (the ranking of ``search-index`` /
# ``search`` and ``--show-sections``). 3 by default: reference pages name each
# API in an H3 (Vitest's ``Vi``: ``## Mock Modules`` / ``### vi.mock``).
_INDEX_HEADING_LEVELS = (2, 3)
_DEFAULT_INDEX_HEADING_LEVEL = 3
# What a page reference may be, tried in the order the profile lists them. The
# default is the order before ``page_ref_forms`` existed.
_PAGE_REF_FORMS = ("int", "url", "slug", "title", "url_substring")
_DEFAULT_PAGE_REF_FORMS = ("int", "title", "url_substring")
# How a ``Section:`` line links into its page (``heading_anchor_slug`` styles):
# ``github`` = Mintlify / GitHub heading ids (words joined with ``-``),
# ``devsite`` = Google DevSite heading ids (words joined with ``_``).
_ANCHOR_STYLES = ("github", "devsite")
_PAGE_REF_HELP = "Page number, or what the profile's page_ref_forms allow (title / URL substring by default)"
PRESETS_FILE = os.path.join(os.path.dirname(os.path.realpath(__file__)), "presets.json")
_PAGE_URL_FORMS = '"none", "h1-link", "frontmatter:<key>", "line:<prefix>" or "link:<link text>"'
_FM_KEY_NAME_RE = re.compile(r"^[A-Za-z_][\w-]*$")
_FM_DELIM_RE = re.compile(r"^(-{3,}|\+{3,})$")


def default_sources_file() -> str:
    """``$LLMS_DOCS_SOURCES_FILE`` > ``$XDG_CONFIG_HOME/llms-docs/sources.json``
    > ``~/.config/llms-docs/sources.json``.

    A config file, not a cache: it lives under the config dir so that
    clearing the download cache does not delete the user's profiles. A
    relative ``$XDG_CONFIG_HOME`` is ignored per the XDG spec.
    """
    override = os.environ.get(SOURCES_ENV)
    if override:
        return os.path.expanduser(override)
    xdg = os.environ.get("XDG_CONFIG_HOME")
    if xdg:
        expanded = os.path.expanduser(xdg)
        if os.path.isabs(expanded):
            return os.path.join(expanded, "llms-docs", "sources.json")
    return os.path.join(os.path.expanduser("~/.config"), "llms-docs", "sources.json")


def _bad(path: str, msg: str) -> None:
    die(f"{path}: {msg} ({README_HINT})")


def _parse_page_url(path: str, name: str, value) -> tuple[str, str] | None:
    """``"none"`` / ``"h1-link"`` / ``"frontmatter:<key>"`` / ``"line:<prefix>"`` /
    ``"link:<link text>"`` -> (kind, arg)."""
    if value is None or value == "none":
        return None
    if value == "h1-link":
        return ("h1-link", "")
    if not isinstance(value, str) or ":" not in value:
        _bad(path, f"sources.{name}.page_url must be {_PAGE_URL_FORMS}")
    kind, arg = value.split(":", 1)
    if kind == "frontmatter" and _FM_KEY_NAME_RE.match(arg):
        return ("frontmatter", arg)
    if kind in ("line", "link") and arg.strip():
        return (kind, arg)
    _bad(path, f"sources.{name}.page_url must be {_PAGE_URL_FORMS}")
    return None


def _parse_drop_lines(path: str, name: str, value) -> list:
    if value is None:
        return []
    if not isinstance(value, list) or not all(isinstance(v, str) and v for v in value):
        _bad(path, f"sources.{name}.drop_lines must be a list of regular expressions")
    out = []
    for v in value:
        try:
            out.append(re.compile(v))
        except re.error as e:
            _bad(path, f"sources.{name}.drop_lines has an invalid regular expression {v!r}: {e}")
    return out


def _validate_profile(path: str, name: str, raw, at: str | None = None) -> dict:
    """Validate the profile *raw* of source *name*. *at* is where a problem
    is reported (``sources.<at>``): the name, or one of its split candidates."""
    at = at or name
    if not _NAME_RE.match(name):
        _bad(path, f"source name {name!r} must match {_NAME_RE.pattern}")
    if not isinstance(raw, dict):
        _bad(path, f"sources.{at} must be an object")
    unknown = set(raw) - _PROFILE_KEYS
    if unknown:
        _bad(path, f"sources.{at} has unknown keys: {', '.join(sorted(unknown))}")
    if "members" in raw and at == name:
        return _validate_members_profile(path, name, raw)
    body = raw.get("body", "full")
    if body not in _BODIES:
        _bad(path, f"sources.{at}.body must be one of: {', '.join(_BODIES)}")
    if body == "fetch":
        return _validate_fetch_profile(path, name, raw)
    for key in _FETCH_ONLY_KEYS:
        if key in raw:
            _bad(path, f'sources.{at}.{key} is only valid with body "fetch"')
    if raw.get("split") == "auto" and at == name:
        return _validate_auto_profile(path, name, raw)
    if "split_candidates" in raw:
        _bad(path, f'sources.{at}.split_candidates is only valid with split "auto"')
    url = raw.get("url")
    if not isinstance(url, str) or not re.match(r"^https?://\S+$", url):
        _bad(path, f"sources.{at}.url must be an http(s) URL of the site's llms-full.txt")
    if not isinstance(raw.get("description", ""), str):
        _bad(path, f"sources.{at}.description must be a string")
    split = raw.get("split")
    if split not in _SPLITS:
        # a candidate's split cannot be "auto" again
        allowed = _SPLITS if at != name else (*_SPLITS, "auto")
        _bad(path, f"sources.{at}.split must be one of: {', '.join(allowed)}")
    profile = {
        "name": name,
        "url": url,
        "split": split,
        "description": raw.get("description", ""),
        "frontmatter_key": "title",
        "frontmatter_delimiter": "---",
        "line_prefix": None,
        "page_url": _parse_page_url(path, at, raw.get("page_url")),
        "url_base": None,
        "drop_lines": _parse_drop_lines(path, at, raw.get("drop_lines")),
        "skip_empty": raw.get("skip_empty", False),
        "origin": path,
    }
    if not isinstance(profile["skip_empty"], bool):
        _bad(path, f"sources.{at}.skip_empty must be true or false")
    if split == "frontmatter":
        key = raw.get("frontmatter_key", "title")
        if not isinstance(key, str) or not _FM_KEY_NAME_RE.match(key):
            _bad(path, f"sources.{at}.frontmatter_key must be a YAML key name")
        profile["frontmatter_key"] = key
        delim = raw.get("frontmatter_delimiter", "---")
        if not isinstance(delim, str) or not _FM_DELIM_RE.match(delim):
            _bad(path, f"sources.{at}.frontmatter_delimiter must be a line of 3 or more '-' or '+'")
        profile["frontmatter_delimiter"] = delim
    else:
        for key in ("frontmatter_key", "frontmatter_delimiter"):
            if key in raw:
                _bad(path, f'sources.{at}.{key} is only valid with split "frontmatter"')
    needs_url = raw.get("h1_needs_url", False)
    if not isinstance(needs_url, bool):
        _bad(path, f"sources.{at}.h1_needs_url must be true or false")
    if needs_url and split != "h1":
        _bad(path, f'sources.{at}.h1_needs_url is only valid with split "h1"')
    if needs_url and not (profile["page_url"] and profile["page_url"][0] in ("line", "link", "h1-link")):
        _bad(path, f'sources.{at}.h1_needs_url needs page_url "h1-link", "line:<prefix>" or "link:<link text>"')
    profile["h1_needs_url"] = needs_url
    if split == "line":
        prefix = raw.get("line_prefix")
        if not isinstance(prefix, str) or not prefix.strip():
            _bad(path, f'sources.{at}.line_prefix is required with split "line" (e.g. "Source:")')
        profile["line_prefix"] = prefix
        if "page_url" not in raw:
            # The delimiter line carries the page URL (Drizzle's ``Source: <url>``).
            profile["page_url"] = ("line", prefix)
    elif "line_prefix" in raw:
        _bad(path, f'sources.{at}.line_prefix is only valid with split "line"')
    if profile["page_url"] and profile["page_url"][0] == "frontmatter" and split != "frontmatter":
        _bad(path, f'sources.{at}.page_url "frontmatter:<key>" is only valid with split "frontmatter"')
    if profile["page_url"] and profile["page_url"][0] == "h1-link" and split != "h1":
        _bad(path, f'sources.{at}.page_url "h1-link" is only valid with split "h1"')
    base = raw.get("url_base")
    if base is not None:
        if not isinstance(base, str) or not re.match(r"^https?://\S+$", base):
            _bad(path, f"sources.{at}.url_base must be an http(s) URL")
        profile["url_base"] = base
    prefix = raw.get("url_prefix")
    if prefix is not None:
        if not isinstance(prefix, str) or not re.match(r"^https?://\S+$", prefix):
            _bad(path, f"sources.{at}.url_prefix must be an http(s) URL")
        if base is not None:
            _bad(path, f"sources.{at} has both url_base and url_prefix (use one)")
    profile["url_prefix"] = prefix
    index_url = raw.get("index_url")
    if index_url is not None and (not isinstance(index_url, str) or not re.match(r"^https?://\S+$", index_url)):
        _bad(path, f"sources.{at}.index_url must be an http(s) URL of the llms.txt for the same docs as url (not a 2-level index)")
    profile["index_url"] = index_url
    profile["body"] = "full"
    _validate_display_keys(path, at, raw, profile)
    return profile


def _validate_fetch_profile(path: str, name: str, raw: dict) -> dict:
    """``body: "fetch"``: no ``llms-full.txt``. The ``index_url`` entries are
    the pages (ranked with ``rank_from: "index"``, numbered in ``llms.txt``
    order) and a page is fetched from its entry's URL when a command needs
    its body, into a page cache directory. ``url`` and the keys that say how
    an ``llms-full.txt`` is split and read are refused."""
    extra = set(raw) - _FETCH_PROFILE_KEYS
    if extra:
        _bad(path, f'sources.{name} has body "fetch" (no llms-full.txt; each page is fetched from '
                   f"its llms.txt entry), so these keys do not apply: {', '.join(sorted(extra))}")
    if raw.get("rank_from") != "index":
        _bad(path, f'sources.{name}.body "fetch" needs rank_from "index" (the llms.txt entries are the pages)')
    index_url = raw.get("index_url")
    if not isinstance(index_url, str) or not re.match(r"^https?://\S+$", index_url):
        _bad(path, f'sources.{name}.body "fetch" needs index_url: an http(s) URL of the llms.txt '
                   f"that lists every page")
    if not isinstance(raw.get("description", ""), str):
        _bad(path, f"sources.{name}.description must be a string")
    profile = {
        "name": name, "url": None, "split": "fetch", "body": "fetch",
        "description": raw.get("description", ""), "frontmatter_key": "title",
        "frontmatter_delimiter": "---", "line_prefix": None, "page_url": None, "url_base": None,
        "url_prefix": None, "drop_lines": _parse_drop_lines(path, name, raw.get("drop_lines")),
        "skip_empty": False, "h1_needs_url": False, "index_url": index_url,
        "origin": path,
    }
    _validate_display_keys(path, name, raw, profile)
    page_dir = raw.get("page_cache_dir")
    if page_dir is not None and (not isinstance(page_dir, str) or not _NAME_RE.match(page_dir)):
        _bad(path, f"sources.{name}.page_cache_dir must match {_NAME_RE.pattern}")
    profile["page_cache_dir"] = page_dir
    # search fetches its candidates this many at a time, each with this
    # timeout (seconds); search-content without --page-ref warns above
    # this many pages
    profile["page_fetch_workers"] = _int_key(path, name, raw, "page_fetch_workers", 8, 1, 32)
    profile["page_fetch_timeout"] = _int_key(path, name, raw, "page_fetch_timeout", 30, 1, 600)
    profile["search_content_warn_pages"] = _int_key(path, name, raw, "search_content_warn_pages", 30, 0)
    profile["respect_robots"] = _bool_key(path, name, raw, "respect_robots", False)
    profile["search_content_needs_page_ref"] = _bool_key(path, name, raw, "search_content_needs_page_ref", False)
    return profile


def _int_key(path: str, name: str, raw: dict, key: str, default, low: int, high: int | None = None):
    """An integer key from *low* to *high* (``true`` is refused, though
    ``bool`` is an ``int``); ``None`` when absent with no *default*."""
    value = raw.get(key, default)
    if value is None:
        return None
    if (isinstance(value, bool) or not isinstance(value, int) or value < low
            or (high is not None and value > high)):
        span = f"from {low} to {high}" if high is not None else f"of {low} or more"
        _bad(path, f"sources.{name}.{key} must be an integer {span}")
    return value


def _validate_members_profile(path: str, name: str, raw: dict) -> dict:
    """``members``: *name* is an alias that ``search`` runs on each listed
    source in turn (the other commands read one source and refuse it). The
    names are checked against the configured sources once the user file is
    laid over the presets: a nested alias in ``load_sources``, a missing
    member only when the alias is used (``_get_profile``)."""
    extra = set(raw) - _MEMBERS_PROFILE_KEYS
    if extra:
        _bad(path, f"sources.{name} lists members, so it reads no file of its own: "
                   f"{', '.join(sorted(extra))} cannot go with it (only members and description)")
    members = raw["members"]
    if (not isinstance(members, list) or len(members) < 2
            or not all(isinstance(m, str) and _NAME_RE.match(m) for m in members)
            or len(set(members)) != len(members)):
        _bad(path, f"sources.{name}.members must be a list of 2 or more distinct source names")
    if name in members:
        _bad(path, f"sources.{name}.members must not name {name} itself")
    if not isinstance(raw.get("description", ""), str):
        _bad(path, f"sources.{name}.description must be a string")
    return {"name": name, "members": tuple(members), "description": raw.get("description", ""),
            "origin": path, "url": None, "split": "members", "cache_name": None, "label": None}


def _check_members(sources: dict) -> None:
    """No ``members`` entry names a configured source that is an alias
    itself (an alias of aliases is refused, not flattened). A member that is
    not configured (a preset renamed or removed by an update) is left to
    ``_get_profile``, so it stops only a search on that alias, not every
    command."""
    for name in sources:
        _check_alias(sources, name)


def _check_alias(sources: dict, name: str) -> None:
    """``_check_members`` for the one source *name*."""
    p = sources[name]
    for member in p.get("members") or ():
        if member in sources and sources[member].get("members"):
            _bad(p["origin"], f"sources.{name}.members names {member!r}, which lists members "
                              f"itself ({sources[member]['origin']}); name the sources it lists instead")


def _bool_key(path: str, name: str, raw: dict, key: str, default: bool) -> bool:
    value = raw.get(key, default)
    if not isinstance(value, bool):
        _bad(path, f"sources.{name}.{key} must be true or false")
    return value


def _heading_line_pattern(path: str, name: str, value):
    """``heading_line_pattern``: a regular expression, or null. A body line
    outside a code block that it matches as a whole is read as an H2 whose
    title is the pattern's one group (``"^\\*\\*(\\d+\\.\\d+\\.\\d+)\\*\\*$"``:
    the ``**2.1.310**`` lines that head each release of a changelog)."""
    if value is None:
        return None
    if not isinstance(value, str) or not value:
        _bad(path, f"sources.{name}.heading_line_pattern must be a regular expression (or null)")
    try:
        rx = re.compile(value)
    except re.error as e:
        _bad(path, f"sources.{name}.heading_line_pattern is not a valid regular expression: {e}")
    if rx.groups != 1:
        _bad(path, f"sources.{name}.heading_line_pattern must have exactly one group (the heading title)")
    return rx


def _validate_display_keys(path: str, name: str, raw: dict, profile: dict) -> None:
    """Structure / display keys, each one behaviour and off by default (the
    defaults reproduce the output before the key existed)."""
    profile["strip_trailing_headings"] = _bool_key(path, name, raw, "strip_trailing_headings", False)
    profile["heading_line_pattern"] = _heading_line_pattern(path, name, raw.get("heading_line_pattern"))
    profile["protect_tables"] = _bool_key(path, name, raw, "protect_tables", True)
    profile["compact_pack"] = _bool_key(path, name, raw, "compact_pack", False)
    # fetch-index lists this many entries by default (--limit); 0 or absent = all
    profile["index_page_size"] = _int_key(path, name, raw, "index_page_size", None, 0)
    level = raw.get("min_heading_level")
    # bool is an int subclass: ``true`` must not pass as 1
    if level is not None and (isinstance(level, bool) or level not in _MIN_HEADING_LEVELS):
        _bad(path, f"sources.{name}.min_heading_level must be 1 or 2")
    profile["min_heading_level"] = level
    depth = raw.get("index_heading_level", _DEFAULT_INDEX_HEADING_LEVEL)
    # ``2.0 == 2`` and ``True == 1``: only a plain int passes
    if type(depth) is not int or depth not in _INDEX_HEADING_LEVELS:
        _bad(path, f"sources.{name}.index_heading_level must be 2 or 3")
    profile["index_heading_level"] = depth
    ratio = raw.get("untitled_warn_ratio")
    if ratio is not None:
        if isinstance(ratio, bool) or not isinstance(ratio, (int, float)) or not 0 <= ratio <= 1:
            _bad(path, f"sources.{name}.untitled_warn_ratio must be a number from 0 to 1 (or null)")
        if profile["split"] != "frontmatter":
            _bad(path, f'sources.{name}.untitled_warn_ratio is only valid with split "frontmatter"')
    profile["untitled_warn_ratio"] = ratio
    label = raw.get("label")
    if label is not None and (not isinstance(label, str) or not label.strip()
                              or any(c in label for c in "\r\n")):
        _bad(path, f"sources.{name}.label must be a non-empty one-line string")
    profile["label"] = label
    for key in sorted(_PRESET_ONLY_KEYS & set(raw)):
        if path != PRESETS_FILE:
            _bad(path, f"sources.{name}.{key} is only valid in the bundled presets")
    cache_name = raw.get("cache_name")
    if cache_name is not None and (not isinstance(cache_name, str) or not _NAME_RE.match(cache_name)):
        _bad(path, f"sources.{name}.cache_name must match {_NAME_RE.pattern}")
    profile["cache_name"] = cache_name
    tags_key = raw.get("tags_key")
    if tags_key is not None:
        if not isinstance(tags_key, str) or not _FM_KEY_NAME_RE.match(tags_key):
            _bad(path, f"sources.{name}.tags_key must be a YAML key name (or null)")
        if profile["split"] != "frontmatter":
            _bad(path, f'sources.{name}.tags_key is only valid with split "frontmatter"')
    profile["tags_key"] = tags_key
    yaml_values = _bool_key(path, name, raw, "frontmatter_yaml_values", False)
    if yaml_values and profile["split"] != "frontmatter":
        _bad(path, f'sources.{name}.frontmatter_yaml_values is only valid with split "frontmatter"')
    profile["frontmatter_yaml_values"] = yaml_values
    guard = _bool_key(path, name, raw, "join_rate_guard", False)
    if guard and not profile["index_url"]:
        _bad(path, f"sources.{name}.join_rate_guard needs index_url (the llms.txt whose page URLs are checked)")
    if guard and profile["page_url"] is None:
        _bad(path, f"sources.{name}.join_rate_guard needs page_url (the pages' own URLs are what the index is checked against)")
    profile["join_rate_guard"] = guard
    _validate_hit_display_keys(path, name, raw, profile)
    _validate_page_ref_keys(path, name, raw, profile)
    _validate_index_keys(path, name, raw, profile)
    _validate_link_keys(path, name, raw, profile)


def _validate_link_keys(path: str, name: str, raw: dict, profile: dict) -> None:
    """``link_annotations`` / ``link_path_aliases``: ``content`` appends
    `` → [doc_idx N]`` after an in-body link to another page (off by default)."""
    on = _bool_key(path, name, raw, "link_annotations", False)
    if on:
        if profile["page_url"] is None and not profile["index_url"]:
            _bad(path, f"sources.{name}.link_annotations needs page_url or index_url "
                       f"(links are matched against the pages' URLs)")
    aliases = raw.get("link_path_aliases")
    if aliases is not None:
        if not on:
            _bad(path, f"sources.{name}.link_path_aliases is only valid with link_annotations true")
        if (not isinstance(aliases, list)
                or not all(isinstance(pair, list) and len(pair) == 2 and pair[0] != pair[1]
                           and all(isinstance(p, str) and p.startswith("/") and p.endswith("/")
                                   for p in pair)
                           for pair in aliases)):
            _bad(path, f'sources.{name}.link_path_aliases must be a list of pairs of path prefixes '
                       f'such as ["/docs/en/", "/en/"]')
    profile["link_annotations"] = on
    profile["link_path_aliases"] = tuple(tuple(pair) for pair in aliases or ())


_RANK_FROM = ("pages", "index")
_INDEX_JOINS = ("title", "url")


def _validate_index_keys(path: str, name: str, raw: dict, profile: dict) -> None:
    """``rank_from`` / ``index_join`` / ``index_group_variants``: rank the
    ``llms.txt`` entries instead of the pages (the index-first engine of
    ``parse-claude-docs.py``). All off by default."""
    rank_from = raw.get("rank_from", "pages")
    if rank_from not in _RANK_FROM:
        _bad(path, f"sources.{name}.rank_from must be one of: {', '.join(_RANK_FROM)}")
    index_join = raw.get("index_join", "title")
    if index_join not in _INDEX_JOINS:
        _bad(path, f"sources.{name}.index_join must be one of: {', '.join(_INDEX_JOINS)}")
    group = _bool_key(path, name, raw, "index_group_variants", False)
    list_urls = _bool_key(path, name, raw, "list_page_urls", True)
    if rank_from == "index" and "list_page_urls" in raw:
        # the index listings print the entries' own URLs, which their refs
        # (URL slugs, full URLs) are made from
        _bad(path, f'sources.{name}.list_page_urls is only valid with rank_from "pages" (the default)')
    if rank_from == "index":
        if not profile["index_url"]:
            _bad(path, f'sources.{name}.rank_from "index" needs index_url (the llms.txt whose entries are ranked)')
        if not {"slug", "url"} <= set(profile["page_ref_forms"]):
            # an entry not joined to a page is listed by its URL slug (by its
            # full URL when the index lists that URL twice), which has to be
            # a page_ref the follow-up commands accept
            _bad(path, f'sources.{name}.rank_from "index" needs "slug" and "url" in page_ref_forms '
                       f"(entries not joined to a page are listed by URL slug; a URL listed twice "
                       f"is shown by its full URL)")
        if index_join == "title" and profile["page_url"] is not None:
            _bad(path, f'sources.{name}.rank_from "index" with page_url needs index_join "url" '
                       f"(entries listed by URL slug must match the pages' own URLs)")
    else:
        for key, on in (("index_join", "index_join" in raw), ("index_group_variants", group)):
            if on:
                _bad(path, f'sources.{name}.{key} is only valid with rank_from "index"')
    if index_join == "url":
        if profile["page_url"] is None:
            _bad(path, f'sources.{name}.index_join "url" needs page_url (the pages\' own URLs are '
                       f"what the index entries are joined to)")
        if profile["join_rate_guard"]:
            _bad(path, f'sources.{name}.join_rate_guard is redundant with index_join "url" '
                       f"(search always checks the join rate then)")
    keeps_full_search = _bool_key(path, name, raw, "h3_only_keeps_full_search", False)
    if keeps_full_search and rank_from != "pages":
        _bad(path, f'sources.{name}.h3_only_keeps_full_search is only valid with rank_from "pages" (the default)')
    if keeps_full_search and profile["index_heading_level"] != 3:
        _bad(path, f"sources.{name}.h3_only_keeps_full_search needs index_heading_level 3 "
                   f"(with 2 no candidate comes from an H3)")
    profile["h3_only_keeps_full_search"] = keeps_full_search
    keeps_h2 = _bool_key(path, name, raw, "h3_keeps_h2_results", False)
    if keeps_h2 and rank_from != "pages":
        _bad(path, f'sources.{name}.h3_keeps_h2_results is only valid with rank_from "pages" (the default)')
    if keeps_h2 and profile["index_heading_level"] != 3:
        _bad(path, f"sources.{name}.h3_keeps_h2_results needs index_heading_level 3 "
                   f"(with 2 the index reads H1 / H2 only already)")
    profile["h3_keeps_h2_results"] = keeps_h2
    profile["rank_from"] = rank_from
    profile["list_page_urls"] = list_urls
    profile["index_join"] = index_join
    profile["index_group_variants"] = group


def _validate_hit_display_keys(path: str, name: str, raw: dict, profile: dict) -> None:
    """``anchor_style`` / ``show_overflow``: what a ``search`` /
    ``search-content`` hit block adds (both off by default)."""
    style = raw.get("anchor_style")
    if style is not None:
        if style not in _ANCHOR_STYLES:
            _bad(path, f"sources.{name}.anchor_style must be one of: {', '.join(_ANCHOR_STYLES)} (or null)")
        if profile["page_url"] is None and not profile["index_url"]:
            _bad(path, f"sources.{name}.anchor_style needs page_url or index_url "
                       f"(the anchor links into the page's URL)")
    profile["anchor_style"] = style
    profile["show_overflow"] = _bool_key(path, name, raw, "show_overflow", False)


def _validate_page_ref_keys(path: str, name: str, raw: dict, profile: dict) -> None:
    """``page_ref_forms`` / ``page_url_strip_suffix`` (page references by URL or
    slug, opt-in per profile)."""
    forms = raw.get("page_ref_forms")
    if forms is None:
        forms = list(_DEFAULT_PAGE_REF_FORMS)
    elif (not isinstance(forms, list) or not forms
            or not all(isinstance(f, str) and f in _PAGE_REF_FORMS for f in forms)
            or len(set(forms)) != len(forms)):
        _bad(path, f"sources.{name}.page_ref_forms must be a non-empty list of distinct forms "
                   f"from: {', '.join(_PAGE_REF_FORMS)}")
    if forms[0] != "int":
        # the listings and retry commands print page indexes as refs; a form
        # tried before "int" could take such a number for a title or URL
        _bad(path, f'sources.{name}.page_ref_forms must start with "int" (the listings print page '
                   f"indexes as page refs)")
    needs_url = [f for f in forms if f in ("url", "slug")]
    if needs_url and profile["page_url"] is None and not profile["index_url"]:
        _bad(path, f'sources.{name}.page_ref_forms "{needs_url[0]}" needs page_url or index_url '
                   f"(the pages' URLs are what it is matched against)")
    profile["page_ref_forms"] = tuple(forms)
    suffix = raw.get("page_url_strip_suffix")
    if suffix is not None:
        if (not isinstance(suffix, str) or not suffix or re.search(r"[\s/?#]", suffix)):
            _bad(path, f"sources.{name}.page_url_strip_suffix must be a suffix such as "
                       f'".md.txt" (no spaces, "/", "?" or "#"), or null')
        if not needs_url and profile["anchor_style"] is None:
            _bad(path, f'sources.{name}.page_url_strip_suffix is only used by the "url" and "slug" '
                       f"page_ref_forms and by anchor_style")
    profile["page_url_strip_suffix"] = suffix


# Keys that say how one split candidate reads the pages. With split "auto"
# they go in each of ``split_candidates`` and not next to ``split``; every
# other key is shared by the candidates.
_CANDIDATE_KEYS = {
    "split", "page_url", "frontmatter_key", "frontmatter_delimiter", "line_prefix", "h1_needs_url",
    "tags_key", "frontmatter_yaml_values", "untitled_warn_ratio", "strip_trailing_headings",
}


def _validate_auto_profile(path: str, name: str, raw: dict) -> dict:
    """``split: "auto"``: each of ``split_candidates`` (the per-candidate
    keys, merged over the shared ones) is validated as a profile of its own.
    The result is the first candidate's profile with ``split`` set to
    ``"auto"`` and the validated candidates under ``split_candidates``;
    ``resolve_split`` picks one per file."""
    shared = {k: v for k, v in raw.items() if k not in ("split", "split_candidates")}
    for key in sorted(_CANDIDATE_KEYS & set(shared)):
        _bad(path, f'sources.{name}.{key} goes in each of split_candidates with split "auto"')
    cands = raw.get("split_candidates")
    if not isinstance(cands, list) or len(cands) < 2 or not all(isinstance(c, dict) for c in cands):
        _bad(path, f'sources.{name}.split_candidates must be a list of 2 or more objects with split "auto"')
    # the shared keys alone first, so that a bad one is reported next to
    # split "auto" and not in a candidate; none of them depends on the split,
    # and "line" (whose page URL is on its delimiter) satisfies the keys
    # that need a page URL
    _validate_profile(path, name, {**shared, "split": "line", "line_prefix": "Source: "})
    profiles = []
    for i, cand in enumerate(cands):
        at = f"{name}.split_candidates[{i}]"
        unknown = set(cand) - _PROFILE_KEYS
        if unknown:
            _bad(path, f"sources.{at} has unknown keys: {', '.join(sorted(unknown))}")
        extra = set(cand) - _CANDIDATE_KEYS
        if extra:
            _bad(path, f"sources.{at} has keys shared by the candidates: {', '.join(sorted(extra))} "
                       f"(write them next to split \"auto\")")
        p = _validate_profile(path, name, {**shared, **cand}, at=at)
        if p["page_url"] is None:
            _bad(path, f'sources.{at} needs page_url (split "auto" keeps the candidate whose pages carry the most URLs)')
        profiles.append(p)
    profile = dict(profiles[0])
    profile["split"] = "auto"
    profile["split_candidates"] = profiles
    return profile


def resolve_sources_file(args) -> None:
    """Fill ``args.sources_file`` (``None`` when ``--sources-file`` was not
    given) and set ``args.sources_file_explicit``: true when the file came
    from ``--sources-file`` or ``$LLMS_DOCS_SOURCES_FILE``, even if the value
    equals the config-dir default."""
    args.sources_file_explicit = args.sources_file is not None or bool(os.environ.get(SOURCES_ENV))
    if args.sources_file is None:
        args.sources_file = default_sources_file()


def load_sources(path: str, *, explicit: bool, want: str | None = None) -> dict:
    """Bundled presets overlaid by the user's *path* (a user profile replaces
    the preset of the same name). A missing *path* is fine when it is the
    config-dir default — the presets alone are then available — but an
    explicitly given file must exist. Bad JSON / bad profile -> die.

    *want* is the ``--source`` the command reads. When it names a bundled
    preset (``claude-code`` / ``ai-sdk`` / ``nextjs`` …), a problem in the
    user's file that the profiles *want* reads do not have — the file is
    missing or cannot be read, another profile is invalid — is one
    ``WARNING`` line instead, and the rest is used: a mistake made for one
    site must not stop the bundled ones (``_overlay_for_preset``)."""
    sources = _read_sources_file(PRESETS_FILE)
    if want is not None and want in sources:
        return _overlay_for_preset(sources, path, explicit, want)
    if os.path.exists(path):
        sources.update(_read_sources_file(path))
    elif explicit:
        die(f"no sources file at {path} (given by --sources-file or ${SOURCES_ENV}; {README_HINT})")
    _check_members(sources)
    return sources


def _caught(fn, *args):
    """``fn(*args)`` with a ``die`` turned into its message:
    ``(value, None)``, or ``(None, "<message without 'Error: '>")``."""
    err = io.StringIO()
    try:
        with contextlib.redirect_stderr(err):
            return fn(*args), None
    except SystemExit:
        return None, err.getvalue().strip().removeprefix("Error: ") or "invalid (no message)"


def _used_names(want: str, raws: dict, presets: dict) -> list[str]:
    """*want* and, when it is an alias (the user's definition if the file
    has one, else the preset's), its members: the profiles it reads."""
    raw = raws.get(want, presets[want])
    members = raw.get("members") if isinstance(raw, dict) else None
    if isinstance(members, (list, tuple)):
        return [want, *(m for m in members if isinstance(m, str) and m != want)]
    return [want]


def _overlay_for_preset(presets: dict, path: str, explicit: bool, want: str) -> dict:
    """``load_sources`` for a ``--source`` that is a bundled preset.

    * no file at an explicitly given *path*, a file that is not JSON or not
      ``{"sources": {...}}``: one ``WARNING``, the presets alone
    * a profile *want* does not read that is invalid (or an unknown top-level
      key): one ``WARNING``, that profile left out, the rest used
    * a profile *want* reads (itself, or a member of the alias) that is
      invalid: ``Error`` as before (the user meant to change that one)
    * a profile *want* reads that replaces the preset of the same name:
      used, with one ``WARNING`` naming the file
    """
    def note(msg: str) -> None:
        print(f"WARNING: {msg}", file=sys.stderr)

    if not os.path.exists(path):
        if explicit:
            note(f"no sources file at {path} (given by --sources-file or ${SOURCES_ENV}); "
                 f"--source {want} uses the bundled preset ({README_HINT})")
        return presets
    data, problem = _caught(_load_sources_json, path)
    if problem:
        note(f"{problem}; the file is not used, and --source {want} uses the bundled preset")
        return presets
    raws = data["sources"]
    used = _used_names(want, raws, presets)
    problems: list[str] = []
    unknown = set(data) - {"sources"}
    if unknown:
        problems.append(f"{path}: unknown top-level keys: {', '.join(sorted(unknown))} ({README_HINT})")
    user: dict = {}
    for name, raw in raws.items():
        if name in used:
            user[name] = _validate_profile(path, name, raw)
            continue
        profile, problem = _caught(_validate_profile, path, name, raw)
        if problem:
            problems.append(problem)
        else:
            user[name] = profile
    _check_cache_owners(path, user)
    sources = {**presets, **user}
    for name in list(sources):
        if name in used:
            _check_alias(sources, name)
            continue
        _, problem = _caught(_check_alias, sources, name)
        if problem:
            problems.append(problem)
            # an alias --source does not read: left out
            sources.pop(name)
    if problems:
        more = f" (and {len(problems) - 1} more in that file)" if len(problems) > 1 else ""
        note(f"{problems[0]}{more}; left out, since --source {want} does not read it")
    for name in used:
        if name in user and name in presets:
            note(f"--source {want} reads sources.{name} from {path}, "
                 f"which replaces the bundled preset of that name")
    return sources


def _load_sources_json(path: str) -> dict:
    """The JSON of one sources file, of the shape ``{"sources": {...}}``.
    Unreadable / bad JSON / another shape -> die."""
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError) as e:
        _bad(path, f"cannot read as JSON: {e}")
    if not isinstance(data, dict) or not isinstance(data.get("sources"), dict):
        _bad(path, 'top level must be {"sources": {"<name>": {...}}}')
    return data


def _read_sources_file(path: str) -> dict:
    """Read and validate one sources file. Bad JSON / bad profile -> die."""
    data = _load_sources_json(path)
    unknown = set(data) - {"sources"}
    if unknown:
        _bad(path, f"unknown top-level keys: {', '.join(sorted(unknown))}")
    profiles = {name: _validate_profile(path, name, raw) for name, raw in data["sources"].items()}
    _check_cache_owners(path, profiles)
    return profiles


def _check_cache_owners(path: str, profiles: dict) -> None:
    """One cache file and one page cache per corpus in *path*'s *profiles*."""
    owners: dict = {}
    for name, p in profiles.items():
        if p["cache_name"] is not None:
            if p["cache_name"] in owners:
                _bad(path, f"sources.{name}.cache_name {p['cache_name']!r} is also used by "
                           f"sources.{owners[p['cache_name']]} (one cache file per corpus)")
            owners[p["cache_name"]] = name
    page_dirs: dict = {}
    for name, p in profiles.items():
        if p.get("body") == "fetch":
            page_dir = _page_dir_name(p)
            if page_dir in page_dirs:
                _bad(path, f"sources.{name} caches its pages in {page_dir!r}, as "
                           f"sources.{page_dirs[page_dir]} does (one page cache per corpus)")
            page_dirs[page_dir] = name


def _missing_members(sources: dict, profile: dict) -> list[str]:
    """The ``members`` of *profile* that are not configured sources."""
    return [m for m in profile.get("members") or () if m not in sources]


def _get_profile(args, *, members_ok: bool = False) -> dict:
    """The profile ``--source`` names. A ``members`` alias is only for
    ``search`` (*members_ok*), which gets it with ``member_profiles``; any
    other command exits 2 naming the sources to pick from."""
    sources = load_sources(args.sources_file, explicit=args.sources_file_explicit, want=args.source)
    if args.source not in sources:
        known = ", ".join(sorted(sources)) or "(none)"
        die(f"unknown --source {args.source!r}. Configured: {known}")
    profile = sources[args.source]
    if profile.get("members"):
        names = profile["members"]
        missing = _missing_members(sources, profile)
        if missing:
            die(f"--source {args.source} lists members that are not configured sources: "
                f"{', '.join(missing)} (in {profile['origin']}; a bundled preset may have been "
                f"renamed or removed). Configured: {', '.join(sorted(sources))}")
        if not members_ok:
            die(f"--source {args.source} names several sources ({', '.join(names)}); only 'search' "
                f"reads several at once. Give '{args.command}' one of them: "
                + " / ".join(f"--source {m}" for m in names), code=2)
        return dict(profile, member_profiles=[sources[m] for m in names])
    return profile


# ---------------------------------------------------------------------------
# Splitters. Each returns [{"title", "url", "body_lines", "min_level"}].
# ---------------------------------------------------------------------------

_H1_RE = re.compile(r"^#\s+(.+?)\s*#*\s*$")
_HEADING_RE = re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$")


def _split_title_id(doc: dict) -> dict:
    """*doc* whose title is a heading's text: a trailing explicit id
    (``# Migrating to Vitest 5.0 {#vitest-5}``, ``split_heading_id``) comes
    off the title, and the heading as written stays as ``raw_title`` (only
    then), which a ``title`` page_ref still matches."""
    title, _anchor_id = split_heading_id(doc["title"])
    if title != doc["title"]:
        doc["raw_title"] = doc["title"]
        doc["title"] = title
    return doc


def _first_heading(body_lines: list[str], fence=None) -> str:
    """First heading outside a code fence, as written (``_split_title_id``
    takes its id off). *fence* is a ``_Fence`` for the ``line`` shape;
    otherwise the shared ``FenceTracker`` is used."""
    if fence is not None:
        for line in body_lines:
            text = line.rstrip("\n\r")
            was_open = fence.open is not None
            fence.update(text)
            if was_open or fence.open is not None:
                continue
            m = _HEADING_RE.match(text)
            if m:
                return m.group(2).strip()
        return ""
    tracker = FenceTracker()
    for line in body_lines:
        was = tracker.in_fence
        tracker.update(line)
        if was or tracker.in_fence:
            continue
        m = _HEADING_RE.match(line.rstrip("\n\r"))
        if m:
            return m.group(2).strip()
    return ""


def _line_url(body_lines: list[str], prefix: str, limit: int = 10) -> str:
    """URL on the first ``<prefix> <url>`` line among the first *limit* lines."""
    for line in body_lines[:limit]:
        if line.startswith(prefix):
            value = line[len(prefix):].strip()
            if value:
                return value.split()[0]
    return ""


def _link_url(body_lines: list[str], text: str, limit: int = 20) -> str:
    """Target of the first Markdown link ``[<text>](<url>)`` among the first
    *limit* lines (Cloudflare: ``[View as Markdown](https://…/index.md)``)."""
    needle = f"[{text}]("
    for line in body_lines[:limit]:
        pos = line.find(needle)
        if pos < 0:
            continue
        rest = line[pos + len(needle):]
        end = rest.find(")")
        if end > 0 and not any(c.isspace() for c in rest[:end]):
            return rest[:end]
    return ""


def _body_url(body_lines: list[str], rule) -> str:
    """Page URL from the body for a ``line:`` / ``link:`` rule, else ``""``."""
    if rule and rule[0] == "line":
        return _line_url(body_lines, rule[1])
    if rule and rule[0] == "link":
        return _link_url(body_lines, rule[1])
    return ""


# What a ``line:`` / ``link:`` rule reads at most (``_line_url`` / ``_link_url``)
_BODY_URL_LINES = 20


def _lines_in_block(lines: list[str], start: int, fence: FenceTracker) -> list[str]:
    """The lines from *start* that are still inside the code block *fence* is
    in, ``_BODY_URL_LINES`` at most. *fence* is advanced (pass a copy). The URL
    of a page head inside a code block is looked for there only: past the
    block's end, the next page's own ``Source:`` line would be taken for it.
    None when the block closed before *start* (a frontmatter example's YAML
    may close it with an indented fence line): a block that opens after that
    is another one."""
    out = []
    if not fence.in_fence:  # the block closed before *start*: no line is in it
        return out
    for line in lines[start:start + _BODY_URL_LINES]:
        fence.update(line)
        if not fence.in_fence:
            break
        out.append(line)
    return out


def _split_notes(docs: list[dict], notes: dict) -> None:
    """Put what a splitter found about the file on every page, for
    ``_warn_if_split_suspect``: ``skip_empty`` may drop the first one."""
    if notes:
        for d in docs:
            d["split_notes"] = notes


def split_h1(lines: list[str], profile: dict) -> list[dict]:
    docs: list[dict] = []
    fence = FenceTracker()
    title = None
    start = 0
    rule = profile["page_url"]
    # an H1 inside a code block, with the page URL the rule finds for it: a
    # page head the block hid (a shell "# comment" has no such URL)
    look = bool(rule) and rule[0] in ("line", "link", "h1-link")
    opened = 0
    inside: list[tuple[int, int]] = []
    for i, line in enumerate(lines):
        was = fence.in_fence
        fence.update(line)
        if was or fence.in_fence:
            if not was:
                opened = i
            elif look and line.startswith("#"):
                m = _H1_RE.match(line.rstrip("\n\r"))
                if m and (_h1_link(m.group(1).strip())[1] if rule[0] == "h1-link"
                          else _body_url(_lines_in_block(lines, i + 1, copy.copy(fence)), rule)):
                    inside.append((i + 1, opened + 1))
            continue
        m = _H1_RE.match(line.rstrip("\n\r"))
        if not m:
            continue
        if title is not None:
            docs.append({"title": title, "body_lines": lines[start:i]})
        title = m.group(1).strip()
        start = i + 1
    if title is not None:
        docs.append({"title": title, "body_lines": lines[start:]})
    for d in docs:
        d["url"] = _body_url(d["body_lines"], rule)
        d["min_level"] = None  # the H1 is the delimiter, so sections start at H2
        if rule and rule[0] == "h1-link":
            d["title"], d["url"] = _h1_link(d["title"])
    if profile["h1_needs_url"]:
        docs = _merge_urlless_h1(docs)
    _split_notes(docs, {"inside_code_pages": inside} if inside else {})
    # after the merge, which puts a folded H1 back into the body as written
    return [_split_title_id(d) for d in docs]


def _closing(text: str, start: int, opener: str, closer: str) -> int:
    """Index of the *closer* that balances the *opener* at *text[start]*, or
    -1. A backslash escapes the next character."""
    depth = 0
    i = start
    while i < len(text):
        if text[i] == "\\":
            i += 2
            continue
        if text[i] == opener:
            depth += 1
        elif text[i] == closer:
            depth -= 1
            if depth == 0:
                return i
        i += 1
    return -1


def _h1_link(title: str) -> tuple[str, str]:
    """``page_url: "h1-link"``: ``[Title](<url>)`` as a whole H1 is the page's
    title and URL (Gemini CLI), the title may hold brackets of its own. Anything
    else is the title as written, no URL: two links in one H1, or a link with
    words after it, name no one page."""
    if title.startswith("["):
        close = _closing(title, 0, "[", "]")
        if close > 0 and title[close + 1:close + 2] == "(" and _closing(title, close + 1, "(", ")") == len(title) - 1:
            url = title[close + 2:-1]
            if _URLISH_RE.match(url) and title[1:close].strip():
                return title[1:close].strip(), url
    return title, ""


def _merge_urlless_h1(docs: list[dict]) -> list[dict]:
    """Fold an H1 that has no page URL under it back into the page before it.

    Sites that put ``Source: <url>`` under every page title (Mintlify: Bun,
    MCP) also use H1 inside a page body; without a URL such an H1 is a
    heading, not a page. A URL-less H1 before the first page is kept as is.
    """
    out: list[dict] = []
    for d in docs:
        if not d["url"] and out and out[-1]["url"]:
            out[-1]["body_lines"] = out[-1]["body_lines"] + [f"# {d['title']}\n"] + d["body_lines"]
            # the page now holds an H1, so sections start at H1: the folded
            # heading is listed and its subsections nest under it
            out[-1]["min_level"] = 1
        else:
            out.append(d)
    return out


_FM_KEY_RE = re.compile(r"^([A-Za-z_][\w-]*)\s*:\s*(.*)$")
_FM_LIST_RE = re.compile(r"^\s*- ")
_FM_CONTINUATION_RE = re.compile(r"^\s+\S")
# an indented ``key:`` line: a nested mapping under a key with no value
_FM_NESTED_KEY_RE = re.compile(r"^\s+[A-Za-z_][\w-]*\s*:(\s|$)")
# ``|`` / ``>`` with an optional chomping and indentation indicator
_FM_BLOCK_SCALAR_RE = re.compile(r"^[|>](?:[-+]?[1-9]?|[1-9][-+])$")
# a line that starts like Markdown, never the rest of a frontmatter value
_FM_PROSE_START_RE = re.compile(r"^(#|[-*+>|`<\[!]|\d+\. )")
# How far the closing delimiter may be from the opening one. Every line in
# between must be YAML-shaped, so a horizontal rule followed by prose is
# rejected at its first prose line whatever this is; the bound only caps the
# scan. It was 30, and platform.claude.com's ``featureMetadata`` blocks
# (a ``supportedModels`` list that grows with each model) reached 43 lines:
# 81 of its 826 pages were not split off and their bodies ran into the page
# before. Kept well above what is measured, as the lists keep growing.
_FM_LOOKAHEAD = 400


def _frontmatter_at(lines: list[str], pos: int, required_key: str,
                    delimiter: str = "---", *,
                    yaml_values: bool = False,
                    cut_off: list | None = None) -> tuple[dict, int, dict] | None:
    """Parse a frontmatter block opening at *pos*; return (fields, end, lists)
    or None. *fields* maps each key to its value as one line of text;
    *lists* maps a key written as a block list (``key:`` then ``- item``
    lines) to its items (quotes removed as in ``_fm_unquote``). *pos* is
    added to *cut_off* when a block with *required_key* was still going at
    the end of the ``_FM_LOOKAHEAD`` lines: it may be a page cut off by the
    bound rather than a rule followed by other text.

    A ``---`` (or the profile's ``frontmatter_delimiter``) opens a block
    only when a closing one follows within ``_FM_LOOKAHEAD`` lines, every
    line in between is YAML-shaped (``key: value`` / ``- item`` / indented
    continuation / blank / the rest of a quoted value), and *required_key*
    is among the keys. A Markdown horizontal rule followed by prose (even
    prose that starts with ``Note:``) is therefore not a page boundary.

    A double-quoted value may span lines, as YAML allows (Vercel writes long
    ``description:`` values that way); the lines up to its closing quote
    belong to the value, whatever they look like, except the closing
    delimiter itself, which always ends the block. An unquoted value may
    also run on to the next lines without indentation (invalid YAML, but
    Cloudflare writes some descriptions so); such a line is taken as part
    of the value unless it looks like Markdown (``_FM_PROSE_START_RE``).

    By default a value is its first line with the quote characters at both
    ends stripped, and indented lines under a key are not read into it.
    With *yaml_values* (the profile key ``frontmatter_yaml_values``) a value
    is read the way YAML does: a quoted value loses one pair of quotes, with
    ``\\"`` / ``\\\\`` resolved in double quotes and ``''`` in single
    quotes; indented lines continue an unquoted or single-quoted value, fill
    a key written with no value, and make up a ``|`` / ``>`` block scalar
    (joined with spaces in every case: a value is shown on one line). An
    indented line starting with ``- `` is text under a value or a block
    scalar, and a list item only under a key with no value. A block scalar
    with no lines under it is empty.
    Indented ``key:`` lines under a key with no value are a nested mapping
    and are not read. Which lines open, belong to and close the block does
    not depend on *yaml_values*.
    """
    if lines[pos].rstrip("\n\r") != delimiter:
        return None
    unquote = _fm_unquote if yaml_values else (lambda v: v.strip("'\""))
    fields: dict = {}
    lists: dict = {}
    parts: dict = {}  # key -> [first-line value, continuation lines...]
    open_key = None  # key whose double-quoted value is still open
    plain_key = None  # key whose unquoted value the next line may continue
    cont_key = None  # key whose value indented lines (or list items) continue
    cont_mode = None  # "plain" / "block" / "empty" / "list" / "map"
    indented: set = set()  # keys an indented line continued (rebuilt from parts)
    for j in range(pos + 1, min(pos + _FM_LOOKAHEAD, len(lines))):
        line = lines[j].rstrip("\n\r")
        if open_key is not None and line == delimiter:
            # a quote left open by mistake: the block still ends here and the
            # value is kept as written (losing the page would be worse)
            open_key = None
        if open_key is not None:
            fields[open_key] += " " + line.strip()
            if _closes_double_quote(line):
                text = fields[open_key].strip()
                fields[open_key] = _fm_unquote(text) if yaml_values else text.strip('"')
                open_key = None
            continue
        if line == delimiter:
            if required_key not in fields:
                return None
            for key in indented:
                fields[key] = _fm_joined(parts[key])
            return fields, j + 1, lists
        if not line.strip():
            plain_key = None
            continue
        if _FM_LIST_RE.match(line):
            if cont_key is not None and cont_mode in ("empty", "list"):
                cont_mode = "list"
                lists.setdefault(cont_key, []).append(_fm_unquote(line.strip()[1:]))
            elif (yaml_values and cont_mode in ("plain", "block")
                  and _FM_CONTINUATION_RE.match(line)):
                # an indented line under a plain value or a block scalar is
                # text even when it starts with ``- `` (YAML reads it so)
                parts[cont_key].append(line.strip())
                indented.add(cont_key)
            continue
        if _FM_CONTINUATION_RE.match(line):
            if cont_mode == "empty" and _FM_NESTED_KEY_RE.match(line):
                cont_mode = "map"
            if yaml_values and cont_mode in ("plain", "block", "empty"):
                parts[cont_key].append(line.strip())
                indented.add(cont_key)
            continue
        m = _FM_KEY_RE.match(line)
        if not m:
            if plain_key is not None and not _FM_PROSE_START_RE.match(line):
                # an unquoted value carried on to an unindented line
                # (Cloudflare writes long descriptions this way)
                fields[plain_key] += " " + line.strip()
                if plain_key in parts:
                    parts[plain_key].append(line.strip())
                continue
            return None
        key, value = m.group(1), m.group(2).strip()
        lists.pop(key, None)
        parts.pop(key, None)
        indented.discard(key)
        cont_key = cont_mode = None
        if value.startswith('"') and not _closes_double_quote(value[1:]):
            open_key = key
            fields[open_key] = value
            plain_key = None
            continue
        fields[key] = unquote(value)
        plain_key = key if value and value[0] not in "'\"|>[{" else None
        if not value:
            cont_key, cont_mode, parts[key] = key, "empty", [""]
        elif _FM_BLOCK_SCALAR_RE.match(value):
            cont_key, cont_mode, parts[key] = key, "block", [None]
            if yaml_values:
                # a block scalar with no lines under it is empty
                fields[key] = ""
        elif not (value[0] in "'\"" and len(value) > 1 and value[-1] == value[0]):
            # unquoted, a flow ``[a, b]`` / ``{…}`` or an open single quote
            cont_key, cont_mode, parts[key] = key, "plain", [value]
    if cut_off is not None and pos + _FM_LOOKAHEAD < len(lines) and required_key in fields:
        cut_off.append(pos)
    return None


def _fm_joined(pieces: list) -> str:
    """The value of a key from its first line and the lines continuing it
    (``pieces[0]`` is ``None`` for a block scalar, whose text is taken as
    written, and ``""`` for a key written with no value)."""
    if pieces[0] is None:
        return " ".join(pieces[1:])
    return _fm_unquote(" ".join(p for p in pieces if p))


def _fm_unquote(value: str) -> str:
    """Remove one pair of YAML quotes. Double-quoted: ``\\"`` and ``\\\\``
    are resolved. Single-quoted: ``''`` is one quote. Anything else has the
    quote characters at its ends stripped, as before."""
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] == '"':
        return re.sub(r'\\(["\\])', r"\1", value[1:-1])
    if len(value) >= 2 and value[0] == value[-1] == "'":
        return value[1:-1].replace("''", "'")
    return value.strip("'\"")


def _closes_double_quote(text: str) -> bool:
    """True when *text* ends with a ``"`` that is not backslash-escaped."""
    text = text.rstrip()
    if not text.endswith('"'):
        return False
    backslashes = len(text[:-1]) - len(text[:-1].rstrip("\\"))
    return backslashes % 2 == 0


def _hidden_frontmatter_url(lines: list[str], pos: int, hit: tuple, rule, fence: FenceTracker) -> str:
    """The page URL *rule* finds for the frontmatter block *hit* that opens at
    *pos* inside a code block (*fence*, before line *pos*): its key, or a
    ``line:`` / ``link:`` line after it in the same block."""
    if rule[0] == "frontmatter":
        return hit[0].get(rule[1], "")
    probe = copy.copy(fence)
    for line in lines[pos:hit[1]]:
        probe.update(line)
    return _body_url(_lines_in_block(lines, hit[1], probe), rule)


def split_frontmatter(lines: list[str], profile: dict) -> list[dict]:
    key = profile["frontmatter_key"]
    delimiter = profile["frontmatter_delimiter"]
    yaml_values = profile.get("frontmatter_yaml_values", False)
    rule = profile["page_url"]
    blocks: list[tuple[dict, int, int, dict]] = []  # (fields, block_start, body_start, lists)
    fence = FenceTracker()
    fence_line = 0
    cut_off: list[int] = []
    # a frontmatter block with the page URL inside a code block: a page head
    # the block hid. (its line, the line the block opened), counted once
    inside: list[tuple[int, int]] = []
    seen_to = 0
    i = 0
    while i < len(lines):
        if not fence.in_fence:
            hit = _frontmatter_at(lines, i, key, delimiter, yaml_values=yaml_values, cut_off=cut_off)
            if hit is not None:
                blocks.append((hit[0], i, hit[1], hit[2]))
                i = hit[1]
                continue
            fence_line = i
        elif rule and i >= seen_to and lines[i].rstrip("\n\r") == delimiter:
            # no cut_off: a long example in the code is not a page cut off by the bound
            hit = _frontmatter_at(lines, i, key, delimiter, yaml_values=yaml_values)
            if hit is not None:
                seen_to = hit[1]
                if _hidden_frontmatter_url(lines, i, hit, rule, fence):
                    inside.append((i + 1, fence_line + 1))
        fence.update(lines[i])
        i += 1
    # What _warn_if_split_suspect reports; only a page that needs it says so
    # (with split "auto", only the candidate that wins is reported).
    notes: dict = {}
    if fence.in_fence:
        notes["unclosed_fence_line"] = fence_line + 1
    if cut_off:
        notes["cut_off_lines"] = [pos + 1 for pos in cut_off]
    if inside:
        notes["inside_code_pages"] = inside
    tags_key = profile.get("tags_key")
    docs = []
    for k, (fields, _start, body_start, lists) in enumerate(blocks):
        end = blocks[k + 1][1] if k + 1 < len(blocks) else len(lines)
        body = lines[body_start:end]
        if rule and rule[0] == "frontmatter":
            url = fields.get(rule[1], "")
        else:
            url = _body_url(body, rule)
        doc = {
            "title": fields.get("title") or _first_heading(body),
            "fm_titled": bool(fields.get("title")),
            "description": fields.get("description", ""),
            "url": url,
            "body_lines": body,
            "min_level": 1,
            "tags": _fm_tags(fields, lists, tags_key) if tags_key else [],
            **({"split_notes": notes} if notes else {}),
        }
        # a frontmatter ``title:`` is not a heading and keeps what it says
        docs.append(doc if doc["fm_titled"] else _split_title_id(doc))
    return docs


def _fm_tags(fields: dict, lists: dict, key: str) -> list[str]:
    """Items of the frontmatter key *key*: a block list (``- a`` lines), a
    flow list ``[a, b]`` or a comma-separated value ``a, b``. Empty items
    are dropped."""
    if key in lists:
        items = lists[key]
    else:
        value = fields.get(key, "").strip()
        m = re.match(r"^\[(.*)\]$", value)
        items = [_fm_unquote(t) for t in (m.group(1) if m else value).split(",")]
    return [t for t in (item.strip() for item in items) if t]


_URLISH_RE = re.compile(r"^(https?://|/)\S*$")
_FENCE_OPEN_RE = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")
_FENCE_CLOSE_RE = re.compile(r"^\s*(`{3,}|~{3,})\s*$")


class _Fence:
    """Code-fence state with the rules the ``line`` shape needs.

    Shares the closer rules with ``_common.FenceTracker``: a line with an
    info string (```` ```ts ````) never *closes* a fence (CommonMark), and a
    closer may be indented any amount (blocks nested in JSX close with an
    indented ```` ``` ````). Written when the shared tracker still took
    info-string lines for closers and lost 299 of 496 page boundaries on
    Drizzle; both now find all 496.

    Differs from ``FenceTracker`` in the opener, which must be indented 0-3
    spaces and, for backticks, carry no backtick in its info string (inline
    code), and in having no MDX comment or blockquote rule (``FenceTracker``
    closes on a run followed by ``*/}`` when the ``{/*`` comment opened
    outside any block, closes a block opened inside a comment when the
    comment ends, and reads fences behind ``>`` markers). ``split_line``
    does not need them: a delimiter inside a fence that never closes before
    the next delimiter is taken as a boundary anyway.
    """

    def __init__(self):
        self.open: tuple[str, int] | None = None

    def closes(self, text: str) -> bool:
        m = _FENCE_CLOSE_RE.match(text)
        return bool(m and self.open and m.group(1)[0] == self.open[0] and len(m.group(1)) >= self.open[1])

    def update(self, text: str) -> None:
        if self.open is None:
            m = _FENCE_OPEN_RE.match(text)
            # a backtick fence's info string may not contain backticks (inline code)
            if m and not (m.group(1)[0] == "`" and "`" in m.group(2)):
                self.open = (m.group(1)[0], len(m.group(1)))
        elif self.closes(text):
            self.open = None


def _untemplated_title(title: str, body: list[str]) -> str:
    """A heading that is a template expression (Kilo Code's Markdoc
    ``# {% $markdoc.frontmatter.title %}``) was never rendered: the title is
    the ``title:`` of the frontmatter the page opens with, when it has one
    (a byte order mark before it does not count: Kilo Code has one such page)."""
    if "{%" not in title and "{{" not in title:
        return title
    pos = next((i for i, line in enumerate(body) if line.strip("\ufeff \t\r\n")), None)
    if pos is None:
        return title
    hit = _frontmatter_at([body[pos].lstrip("\ufeff"), *body[pos + 1:]], 0, "title")
    return (hit[0]["title"] if hit else "") or title


def split_line(lines: list[str], profile: dict) -> list[dict]:
    """One page per ``<prefix><url>`` line, skipping fenced examples of it.

    A delimiter must be the prefix followed by a single URL (absolute, or a
    ``/path``). One seen inside a code fence is an example when that fence
    closes before the next delimiter-looking line; when it does not, the
    fence is malformed (never closed), so the line is taken as a real
    boundary and the fence state is reset — one broken block must not
    swallow every later page.
    """
    prefix = profile["line_prefix"]
    texts = [line.rstrip("\n\r") for line in lines]

    def is_delimiter(text: str) -> bool:
        return text.startswith(prefix) and bool(_URLISH_RE.match(text[len(prefix):].strip()))

    def fence_closes_before_next_delimiter(fence: _Fence, pos: int) -> bool:
        for text in texts[pos + 1:]:
            if is_delimiter(text):
                return False
            if fence.closes(text):
                return True
        return False

    starts: list[int] = []
    # a delimiter read as an example: a page head the block hid, if the block
    # was not an example of one. (its line, the line the block opened)
    inside: list[tuple[int, int]] = []
    opened = 0
    fence = _Fence()
    for i, text in enumerate(texts):
        if is_delimiter(text):
            if fence.open is None or not fence_closes_before_next_delimiter(fence, i):
                starts.append(i)
                fence = _Fence()
                continue
            inside.append((i + 1, opened + 1))
        was_open = fence.open is not None
        fence.update(text)
        if not was_open and fence.open is not None:
            opened = i
    docs = []
    for k, s in enumerate(starts):
        end = starts[k + 1] if k + 1 < len(starts) else len(lines)
        delimiter_url = lines[s][len(prefix):].strip()
        body = lines[s + 1:end]
        # The delimiter always splits; the published URL follows page_url
        # (the default for split "line" is the delimiter's own URL).
        rule = profile["page_url"]
        if rule is None:
            url = ""
        elif rule == ("line", prefix):
            url = delimiter_url
        else:
            url = _body_url(body, rule)
        heading = _first_heading(body, fence=_Fence())
        title = _untemplated_title(heading, body)
        # only a title read from the heading loses an id (not the
        # frontmatter's, nor the URL's last segment below)
        doc = {"title": title, "url": url, "body_lines": body, "min_level": 1}
        if heading and title == heading:
            _split_title_id(doc)
        doc["title"] = doc["title"] or delimiter_url.rstrip("/").rsplit("/", 1)[-1] or "(untitled)"
        docs.append(doc)
    _split_notes(docs, {"inside_code_pages": inside} if inside else {})
    return docs


_SPLITTERS = {"h1": split_h1, "frontmatter": split_frontmatter, "line": split_line}


_RULE_RE = re.compile(r"^ {0,3}([-*_])( *\1){2,} *$")


def _drop_boilerplate(body_lines: list[str], patterns: list) -> list[str]:
    """Remove lines outside code fences that match one of *patterns*. Runs
    after the page URL is read, so a link on a dropped line still counts."""
    fence = FenceTracker()
    out = []
    for line in body_lines:
        was = fence.in_fence
        fence.update(line)
        text = line.rstrip("\n\r")
        if not was and not fence.in_fence and any(p.search(text) for p in patterns):
            continue
        out.append(line)
    return out


def _promote_heading_lines(body_lines: list[str], rx) -> list[str]:
    """``heading_line_pattern``: each line outside a code block that *rx*
    matches as a whole (without its line break) becomes ``## <group>``.
    The anchor of such a heading is made like any other (the rendered page
    gives each release line an id). A title the group leaves empty or one
    that holds a line break keeps the line as it was."""
    fence = FenceTracker()
    out = []
    for line in body_lines:
        was_in = fence.in_fence
        fence.update(line)
        m = None if was_in or fence.in_fence else rx.fullmatch(line.rstrip("\r\n"))
        title = (m.group(1) or "").strip() if m else ""
        if title and "\n" not in title:
            out.append(f"## {title}\n")
        else:
            out.append(line)
    return out


def _strip_trailing_headings(body_lines: list[str]) -> list[str]:
    """Drop the heading lines (and blank lines) dangling at the end of a page.

    Some frontmatter exports put their navigation group labels
    (``## Messages`` / ``### First steps``) between pages, so they land at
    the tail of the page before; with no text under them they would show up
    as empty sections. Same rule as the dedicated Claude docs loader: the
    fence state is not consulted (a page that ends inside a fence never
    closed loses a trailing ``# comment`` line of it)."""
    end = len(body_lines)
    while end > 0:
        k = end - 1
        while k >= 0 and not body_lines[k].strip():
            k -= 1
        if k >= 0 and re.match(r"^#{1,6} ", body_lines[k]):
            end = k
            continue
        break
    return body_lines[:end]


def resolve_split(lines: list[str], profile: dict) -> tuple[int | None, dict, list[dict]]:
    """Split *lines* by *profile*: ``(candidate index, profile used, docs)``.

    For ``split: "auto"`` every one of ``split_candidates`` splits the file
    and the one whose pages carry the most URLs wins (a tie goes to the
    earlier candidate); the index and the candidate's profile are returned
    so that the commands read the chosen candidate's keys. Each candidate
    is a full split, so a file is split once per candidate. Otherwise the
    index is ``None`` and *profile* itself is used.

    Why URLs: the page shape that matches the file finds the page URLs
    (a ``url:`` key in each frontmatter, a ``Source:`` line under each H1),
    and the wrong one finds few or none. Counting the page delimiters
    instead would be fooled by an H1 inside page bodies or by a
    frontmatter example in a code sample."""
    if profile["split"] != "auto":
        return None, profile, split_documents(lines, profile)
    best = None
    for i, cand in enumerate(profile["split_candidates"]):
        docs = split_documents(lines, cand)
        with_url = sum(1 for d in docs if d["url"])
        if best is None or with_url > best[0]:
            best = (with_url, i, cand, docs)
    return best[1], best[2], best[3]


def split_documents(lines: list[str], profile: dict) -> list[dict]:
    if profile["split"] == "auto":
        return resolve_split(lines, profile)[2]
    docs = _SPLITTERS[profile["split"]](lines, profile)
    base = profile["url_base"]
    prefix = profile.get("url_prefix")
    level = profile.get("min_heading_level")
    for d in docs:
        d.setdefault("description", "")
        if d["url"] and base and not re.match(r"^https?://", d["url"]):
            try:
                d["url"] = urljoin(base, d["url"])
            except ValueError:
                # a host urlparse cannot read (``//[name].example.com/x.md``):
                # keep the URL as written, so only fetching that page fails
                pass
        elif d["url"] and prefix and not re.match(r"^https?://", d["url"]):
            # put in front as written: urljoin would drop the prefix's path
            # for a /path (Kilo Code's /docs)
            d["url"] = prefix.rstrip("/") + "/" + d["url"].lstrip("/")
        if profile["drop_lines"]:
            d["body_lines"] = _drop_boilerplate(d["body_lines"], profile["drop_lines"])
        if profile.get("strip_trailing_headings"):
            d["body_lines"] = _strip_trailing_headings(d["body_lines"])
        if profile.get("heading_line_pattern") is not None:
            d["body_lines"] = _promote_heading_lines(
                d["body_lines"], profile["heading_line_pattern"])
        if level is not None:
            # ``None`` is the H2 floor everywhere downstream (PageView, body
            # hits, the full-corpus fallback)
            d["min_level"] = 1 if level == 1 else None
    if profile["skip_empty"]:
        # A heading with no body (Hono's "# Start of Hono documentation"
        # banner, Codex's category titles followed only by a "---" rule)
        # is not a page.
        docs = [d for d in docs if any(line.strip() and not _RULE_RE.match(line) for line in d["body_lines"])]
    return docs


# ---------------------------------------------------------------------------
# Load
# ---------------------------------------------------------------------------

def _cache_path(cache_dir: str, profile: dict) -> str:
    """Cache file for *profile*. The URL is part of the name: reusing a
    source name for another URL (an edited profile, or a second sources
    file) must not serve the previous site's cached corpus under the new
    name until ``--max-age`` expires. A preset's ``cache_name`` (bundled
    presets only, a slug) names the file instead: ``<cache_name>-llms-full.txt``."""
    if profile.get("cache_name"):
        return os.path.join(cache_dir, f"{profile['cache_name']}-llms-full.txt")
    digest = hashlib.sha256(profile["url"].encode("utf-8")).hexdigest()[:12]
    return os.path.join(cache_dir, f"generic-{profile['name']}-{digest}-llms-full.txt")


def _index_cache_path(cache_dir: str, profile: dict) -> str:
    """Cache file for the profile's ``index_url`` (same naming rule as
    ``_cache_path``)."""
    if profile.get("cache_name"):
        return os.path.join(cache_dir, f"{profile['cache_name']}-llms.txt")
    digest = hashlib.sha256(profile["index_url"].encode("utf-8")).hexdigest()[:12]
    return os.path.join(cache_dir, f"generic-{profile['name']}-{digest}-llms.txt")


def _page_dir_name(profile: dict) -> str:
    """The page cache directory of a ``body: "fetch"`` profile, under the
    cache dir: the preset's ``page_cache_dir``, else ``<cache_name>-pages``,
    else ``generic-<name>-<hash of index_url>-pages`` (the URL is in the
    name for the reason given in ``_cache_path``)."""
    if profile.get("page_cache_dir"):
        return profile["page_cache_dir"]
    if profile.get("cache_name"):
        return f"{profile['cache_name']}-pages"
    digest = hashlib.sha256(profile["index_url"].encode("utf-8")).hexdigest()[:12]
    return f"generic-{profile['name']}-{digest}-pages"


def _page_cache_path(cache_dir: str, profile: dict, url: str) -> str:
    """Cache file of the page at *url*: ``page_cache_filename`` (the rule of
    ``parse-firebase.py``) with the host root of ``index_url`` as the prefix.
    The file name carries a hash of the whole URL, and ``fetch_url`` refetches
    a file whose sidecar names another URL, so a page never answers for
    another one."""
    origin = _ORIGIN_RE.match(profile["index_url"])
    prefix = origin.group(0) + "/" if origin else ""
    return os.path.join(cache_dir, _page_dir_name(profile), page_cache_filename(url, prefix))


def _load_docs(args, profile: dict | None = None) -> tuple[dict, str, list[dict]]:
    """Resolve the profile (unless given), fetch (or read ``--file``), and split."""
    profile = profile or _get_profile(args)
    if _fetches_pages(profile):
        raise AssertionError("_load_docs on a body \"fetch\" profile (it has no llms-full.txt)")
    if args.file is None:
        path = fetch_url(
            profile["url"], _cache_path(args.cache_dir, profile),
            user_agent=USER_AGENT, timeout=120, max_age=args.max_age,
        )
    else:
        if not os.path.exists(args.file):
            die(f"--file '{args.file}' does not exist. Drop --file to auto-fetch to the cache.")
        path = args.file
    # with split "auto", the chosen candidate's profile is used from here on
    _choice, profile, docs = resolve_split(load_lines(path), profile)
    assert_parsed(profile["name"], len(docs), path)
    # index_join "url": every page has its own URL, which is what the index
    # entries are joined to (``_entry_docs``); the title join below only
    # gives URL-less pages one, so it is not used then
    title_join = profile["index_url"] and profile["index_join"] != "url"
    index_lines = _load_index_lines(args, profile) if title_join else _local_index_lines(args, profile)
    _warn_if_split_suspect(profile, docs, path, index_lines)
    if title_join:
        label = profile.get("label") or profile["name"]
        if index_lines is not None:
            if profile["join_rate_guard"]:
                # before join_index_urls: the URLs it copies from the index
                # would match the index by construction
                joinable, total = index_join_rate(docs, index_lines)
                if total == 0:
                    # check_join_rate returns silently on 0 entries; say the
                    # guard did not run instead of passing it unseen
                    print(f"WARNING: {label} join_rate_guard: the index has no absolute "
                          "page entries; not checked", file=sys.stderr)
                else:
                    check_join_rate(f"{label} index↔full-text",
                                    joinable, total, advice=_GUARD_ADVICE)
            join_index_urls(docs, index_lines)
        elif profile["join_rate_guard"] and args.file is None:
            # the fetch failed (``--file`` without ``--index-file`` reads no
            # index by design, so that case stays quiet)
            print(f"WARNING: {label} join_rate_guard: the index could not be read; not checked",
                  file=sys.stderr)
    return profile, path, docs


_GUARD_ADVICE = ("The profile may not match the file (check split / page_url: the pages' "
                 "URLs are not the index's), or the upstream format changed. Retry with "
                 "--max-age 0; if it persists, fix the profile or report an issue.")


# A page split this far below the index's count is not a matter of a few pages
# missing from the full text. Measured on the cached corpora with an index:
# Render 0.61 (its llms.txt also lists, under /docs/, the quickstarts its
# llms-full.txt leaves out), the rest from 0.97 up. The broken file that made
# this check (a Next.js llms-full.txt whose closing fences ran into the next
# line): 9 of 474, about 0.02.
_FEW_PAGES_RATIO = 0.5
_SPLIT_ADVICE = ("The file may be broken upstream (--max-age 0 gets a fresh copy), or the profile "
                 "may not match it; if it persists, report an issue.")


def _warn_if_split_suspect(profile: dict, docs: list[dict], path: str, index_lines: list[str] | None) -> None:
    """Say on stderr when the split looks wrong; the split itself stands.

    * a code fence open at the end of the file: every page boundary after it
      went into one page (``split_frontmatter`` does not look for boundaries
      inside a fence, which keeps a frontmatter example in a code block from
      being a page)
    * a frontmatter block cut off by ``_FM_LOOKAHEAD``: not read as a page
    * a page that begins inside a code block (a block left open by a nested
      fence example, or an opener with no closer, until a later block closes
      it): a page head with its URL by ``page_url`` there (a frontmatter
      block, an H1, a ``split: line`` delimiter read as an example) went into
      the page before. Not said with the first case, which covers it
    * far fewer pages than the index has distinct page URLs under the
      directory of the profile's ``url`` (*index_lines*, ``None`` when it is
      not at hand; ``_compared_index_urls``)"""
    label = _label(profile)
    notes = docs[0].get("split_notes", {}) if docs else {}
    if "unclosed_fence_line" in notes:
        print(f"WARNING: {label}: a code block opened near line {notes['unclosed_fence_line']} of {path} "
              f"never closes, so any page after it is part of that page. {_SPLIT_ADVICE}", file=sys.stderr)
    if "cut_off_lines" in notes:
        lines = notes["cut_off_lines"]
        print(f"WARNING: {label}: {len(lines)} frontmatter block(s) of {path} did not close within "
              f"{_FM_LOOKAHEAD} lines (first near line {lines[0]}) and were not read as pages. "
              f"{_SPLIT_ADVICE}", file=sys.stderr)
    if "inside_code_pages" in notes and "unclosed_fence_line" not in notes:
        pages = notes["inside_code_pages"]
        first, opened = pages[0]
        print(f"WARNING: {label}: {len(pages)} page(s) of {path} begin inside a code block (first near "
              f"line {first}, in a block opened near line {opened}), so each is part of the page before it. "
              f"{_SPLIT_ADVICE}", file=sys.stderr)
    if index_lines is None:
        return
    listed, directory = _compared_index_urls(profile, index_lines)
    if len(docs) < len(listed) * _FEW_PAGES_RATIO:
        where = f" under {directory}" if directory else ""
        print(f"WARNING: {label}: {path} split into {len(docs)} pages, but its llms.txt lists "
              f"{len(listed)}{where}. {_SPLIT_ADVICE}", file=sys.stderr)


def _url_directory(url: str) -> str:
    """The directory of *url*: its scheme, host and path up to the last ``/``,
    without the query or fragment (``https://render.com/docs/`` for
    ``https://render.com/docs/llms-full.txt``)."""
    parts = urlsplit(url)
    return f"{parts.scheme}://{parts.netloc}{parts.path[:parts.path.rfind('/') + 1] or '/'}"


def _in_directory(url: str, directory: str) -> bool:
    """True when *url* (as ``normalize_doc_url`` leaves it: no query, fragment,
    ``.md`` or trailing ``/``) is *directory* itself or below it. The host is
    compared ignoring case, the path as written: ``/docs/`` does not hold
    ``/docsearch``. A URL that ``urlsplit`` rejects (a bracketed host that is
    not an IPv6 address, such as ``https://[name].example.com/``, or an
    unbalanced ``[``) is not under it: the count is a diagnostic, and must not
    stop the command."""
    try:
        a, d = urlsplit(url), urlsplit(directory)
    except ValueError:
        return False
    return ((a.scheme, a.netloc.lower()) == (d.scheme, d.netloc.lower())
            and (a.path + "/").startswith(d.path))


def _compared_index_urls(profile: dict, index_lines: list[str]) -> tuple[set, str | None]:
    """The page URLs of the ``llms.txt`` that the page count is compared with,
    and the directory they were counted under (``None``: all of them). Only
    those under the directory of the profile's ``url`` count: an index may
    list more of the site than the full text holds (Render's llms.txt lists
    articles, a blog and a changelog next to the docs; its llms-full.txt is
    the docs). An index with no page under that directory (a full text kept
    elsewhere on the site, or on a mirror) is counted whole, so that the
    check still runs for it. So is the index of a profile whose own ``url``
    ``urlsplit`` rejects."""
    listed = {normalize_doc_url(e["url"]) for e in parse_llms_index(index_lines)
              if not _is_index_file_url(e["url"])}
    try:
        directory = _url_directory(profile["url"])
    except ValueError:  # a url whose host urlsplit rejects: count them all
        return listed, None
    under = {u for u in listed if _in_directory(u, directory)}
    return (under, directory) if under else (listed, None)


def _local_index_lines(args, profile: dict) -> list[str] | None:
    """The profile's ``llms.txt`` when reading it costs no download:
    ``--index-file``, or a cache ``fetch_url`` would serve as is. For a
    command that does not otherwise need the index, so ``None`` also when
    there is none or ``--index-file`` is missing (a command that needs it
    reports that)."""
    if not profile["index_url"]:
        return None
    if args.index_file is not None:
        return load_lines(args.index_file) if os.path.exists(args.index_file) else None
    if args.file is not None:
        return None
    path = cached_if_fresh(_index_cache_path(args.cache_dir, profile), args.max_age, profile["index_url"])
    return load_lines(path) if path is not None else None


def index_join_rate(docs: list[dict], index_lines: list[str]) -> tuple[int, int]:
    """``(joinable, total)``: how many of the ``llms.txt`` entries name the
    URL of a page in *docs* (``.md``, query, fragment and a trailing slash
    ignored on both sides), out of all entries. Entries that link another
    ``llms.txt``-family file are not pages and are not counted."""
    page_urls = {normalize_doc_url(d["url"]) for d in docs if d["url"]}
    entries = [e for e in parse_llms_index(index_lines) if not _is_index_file_url(e["url"])]
    joinable = sum(1 for e in entries if normalize_doc_url(e["url"]) in page_urls)
    return joinable, len(entries)


def _load_index_lines(args, profile: dict) -> list[str] | None:
    """The profile's ``llms.txt`` for URL joining: ``--index-file`` if
    given, else fetched to the cache — but not when ``--file`` reads a local
    corpus (that mode never touches the network). A failed fetch only costs
    the URLs, so it warns instead of exiting."""
    if args.index_file is not None:
        if not os.path.exists(args.index_file):
            die(f"--index-file '{args.index_file}' does not exist")
        return load_lines(args.index_file)
    if args.file is not None:
        return None
    cache = _index_cache_path(args.cache_dir, profile)
    try:
        return load_lines(fetch_url(profile["index_url"], cache, user_agent=USER_AGENT,
                                    timeout=60, max_age=args.max_age, raise_on_error=True))
    except FetchError as e:
        print(f"WARNING: could not fetch {profile['index_url']} ({e}); page URLs from the index are omitted",
              file=sys.stderr)
        return None


def _title_key(title: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[`*_]", "", title)).strip().lower()


# The last path segment of an llms.txt-family file: llms.txt, llms-full.txt,
# llms-small.txt, llms-ctx-full.txt. Measured on real indexes: OpenAI's and
# Cloudflare's root llms.txt link one ``<product>/llms.txt`` per product,
# Hono's links llms-small.txt, Codex's links llms-full.txt and use-cases/llms.txt.
_INDEX_FILE_NAME_RE = re.compile(r"^llms(?:-[a-z0-9]+)*\.txt$", re.IGNORECASE)


def _is_index_file_url(url: str) -> bool:
    """True when *url* names an ``llms.txt``-family file (another index, or a
    full-text export) rather than a page. Query, fragment and a trailing slash
    are ignored; only the last path segment counts, so ``/docs/llms.txt.md``
    and a host that happens to be called ``llms.txt`` are not index files."""
    path = re.sub(r"^https?://[^/]*", "", url.split("#", 1)[0].split("?", 1)[0]).rstrip("/")
    return bool(_INDEX_FILE_NAME_RE.match(path.rsplit("/", 1)[-1]))


def join_index_urls(docs: list[dict], index_lines: list[str]) -> int:
    """Give a URL to each page that has none, from the ``llms.txt`` entry
    with the same title. Only an exact title (ignoring case, spacing and
    ``*_``` marks) that is unique on both sides counts: a near match (index
    "Basic Auth" for page "Basic Auth Middleware"), a title shared by two
    entries, or one shared by two pages (Zod's site banner and its
    ``packages/zod`` page are both "Zod") is left without a URL, because a
    wrong URL misleads more than a missing one (measured on Hono:
    word-prefix matching gave 4 wrong URLs in 40). Entries that link a
    section of a page (a ``?`` or ``#`` in the URL) are not counted as
    page candidates when exactly one entry of the title has neither; if
    every candidate has one (or two have none), the title is left as
    before: one candidate is used, two or more are ambiguous. Entries are read with
    the shared ``parse_llms_index`` (absolute URLs only). An entry that
    links another ``llms.txt``-family file is not a page and is skipped
    before the titles are compared (a 2-level index such as OpenAI's root
    ``llms.txt`` would otherwise give "Sign in with ChatGPT" the URL of its
    ``siwc/llms.txt``); it does not make a page's title ambiguous either.
    Returns the number of pages that got a URL."""
    by_title: dict[str, set] = {}
    for entry in parse_llms_index(index_lines):
        if _is_index_file_url(entry["url"]):
            continue
        by_title.setdefault(_title_key(entry["title"]), set()).add(entry["url"])
    pages_per_title: dict[str, int] = {}
    for d in docs:
        key = _title_key(d["title"])
        pages_per_title[key] = pages_per_title.get(key, 0) + 1
    joined = 0
    for d in docs:
        if d["url"]:
            continue
        key = _title_key(d["title"])
        urls = by_title.get(key, set())
        if pages_per_title[key] != 1:
            continue
        # A section-anchor entry (``<page>?id=<slug>``, ``<page>#<slug>``)
        # is not a page: when exactly one candidate has neither mark, it is
        # the page, and the anchors do not make the title ambiguous.
        # Query URLs that are real pages (Codex's ``?surface=cli``) are
        # treated the same; a plain entry of the same title wins over them.
        plain = {u for u in urls if "?" not in u and "#" not in u}
        if len(plain) == 1:
            d["url"] = next(iter(plain))
            joined += 1
        elif len(urls) == 1:
            d["url"] = next(iter(urls))
            joined += 1
    return joined


# ---------------------------------------------------------------------------
# Index-first engine (rank_from "index")
# ---------------------------------------------------------------------------

def _label(profile: dict) -> str:
    return profile.get("label") or profile["name"]


def _load_index(args, profile: dict) -> tuple[str, list[dict]]:
    """The profile's ``llms.txt`` entries for ``rank_from: "index"``:
    ``--index-file`` if given, else fetched to the cache like the full text
    (a failure with no cache exits). With ``--file`` the index has to be
    given too: ``--file`` never touches the network. Entries that link
    another ``llms.txt``-family file are not pages and are dropped."""
    if args.index_file is not None:
        if not os.path.exists(args.index_file):
            die(f"--index-file '{args.index_file}' does not exist")
        path = args.index_file
    elif args.file is not None:
        die(f"--source {args.source} ranks its llms.txt (rank_from \"index\"): with --file, "
            f"also pass --index-file (a local copy of {profile['index_url']})")
    else:
        path = _polite_fetch(args, profile, profile["index_url"], _index_cache_path(args.cache_dir, profile),
                             timeout=60)
    entries = [e for e in parse_llms_index(load_lines(path)) if not _is_index_file_url(e["url"])]
    assert_parsed(f"{_label(profile)} index", len(entries), path)
    return path, entries


def _cached_docs(args, profile: dict) -> list[dict] | None:
    """The pages, for ``fetch-index`` / ``search-index`` with ``rank_from:
    "index"``, only when they cost no download: ``--file``, or the cached
    ``llms-full.txt`` when ``fetch_url`` would serve it as is (younger than
    ``--max-age``, fetched from the profile's ``url``). A cache that the next
    full-text command would fetch again is not used: page numbers taken from
    it could name other pages after that fetch. ``None`` otherwise (the
    entries are then listed by URL slug)."""
    if args.file is not None:
        if not os.path.exists(args.file):
            die(f"--file '{args.file}' does not exist. Drop --file to auto-fetch to the cache.")
        _choice, used, docs = resolve_split(load_lines(args.file), profile)
        assert_parsed(profile["name"], len(docs), args.file)
        _warn_if_split_suspect(used, docs, args.file, _local_index_lines(args, used))
        return docs
    path = cached_if_fresh(_cache_path(args.cache_dir, profile), args.max_age, profile["url"])
    if path is None:
        return None
    _choice, used, docs = resolve_split(load_lines(path), profile)
    _warn_if_split_suspect(used, docs, path, _local_index_lines(args, used))
    return docs


def _entry_docs(entries: list[dict], docs: list[dict] | None, profile: dict) -> list:
    """For each index entry, the index of its page in *docs*, or ``None``.

    ``index_join: "url"``: the page with the same URL (``.md``, query,
    fragment and a trailing ``/`` ignored). Of pages sharing a URL, the last
    one whose query is the entry's too: ``?surface=cli`` and ``?surface=api``
    are different pages, as for a URL ``page_ref``. Else the last page with
    no query (``api?id=strings``, an anchor of the one ``api`` page). Either
    only when the pages that qualify read the same (one page headed twice);
    different pages under one URL join none. Else,
    for an entry with no query, the first page (the one its URL as a
    ``page_ref`` opens, as its ref does before llms-full.txt is cached when
    the URL is listed twice); else none (``?surface=web``
    is not the ``cli`` or ``api`` page, and joining it would show their
    body under its title).
    ``"title"``: the page with the same title (as ``join_index_urls``
    compares them), when the title is unique among the entries and among the
    pages."""
    if not docs:
        return [None] * len(entries)
    if profile["index_join"] == "url":
        by_url: dict = {}
        for i, d in enumerate(docs):
            nu = normalize_doc_url(d["url"] or "")
            if nu:
                by_url.setdefault(nu, []).append(i)
        return [_join_url_page(by_url.get(normalize_doc_url(e["url"]), []), docs, e["url"], None)
                for e in entries]
    entry_count: dict = {}
    for e in entries:
        key = _title_key(e["title"])
        entry_count[key] = entry_count.get(key, 0) + 1
    by_title: dict = {}
    for i, d in enumerate(docs):
        by_title.setdefault(_title_key(d["title"]), []).append(i)
    out = []
    for e in entries:
        key = _title_key(e["title"])
        pages = by_title.get(key, [])
        out.append(pages[0] if len(pages) == 1 and entry_count[key] == 1 else None)
    return out


def _join_url_page(pages: list[int], docs: list[dict], url: str, suffix: str | None) -> int | None:
    """Of the *pages* (indexes into *docs*) whose URL is *url* up to the
    query, the one *url* is joined to (``_entry_docs``): the last one whose
    query is *url*'s too, else the last with no query (in both cases only
    when the pages that qualify read the same, else ``None``), else, for a
    *url* with no query, the first; else ``None``. URLs are compared by
    ``_ref_url_key`` (*suffix* removed)."""
    want = _ref_url_key_with_query(url, suffix)
    exact = [i for i in pages if _ref_url_key_with_query(docs[i]["url"], suffix) == want]
    bare = [i for i in pages if "?" not in docs[i]["url"].split("#", 1)[0]]
    for same in (exact, bare):
        if same:
            # of several, only copies of one page name it (as for a URL
            # page_ref, ``_url_page``): different pages under one URL leave
            # the entry or link without a page rather than with another one
            return same[-1] if _copies(docs, same) else None
    # the first page, as a URL page_ref resolves it: the ref shown before
    # llms-full.txt is cached opens the same page
    return pages[0] if pages and "?" not in url.split("#", 1)[0] else None


def _entry_refs(entries: list[dict], doc_of: list) -> list[str]:
    """The ``[ref]`` of each entry: its page number when joined, else its URL
    slug, made unique across the whole index. Never the entry's position in
    ``llms.txt``: the page numbers follow ``llms-full.txt``, whose order
    differs, so a position would open another page. A slug is shell-quoted
    (only a URL with characters such as ``'`` or ``&`` in its path needs it),
    since it is meant to be put in place of ``<slug>`` in a command.

    A slug drops the query, so it names whichever page of that URL the
    resolver takes first: ``x?surface=cli`` listed once would open the
    ``x?surface=api`` page when only that one is there. An entry with a
    query is therefore always shown by its full URL, query included, which
    a URL ``page_ref`` resolves to the page with that query, else to the
    page of that URL with no query (``api?id=strings``, a place in the one
    ``api`` page), else to no page."""
    slugs = build_unique_slugs([e["url"] for e in entries], avoid_dash=True)

    def _ref(e: dict) -> str:
        if "?" in e["url"].split("#", 1)[0]:
            return shlex.quote(_ref_url_key_with_query(e["url"], None))
        return shlex.quote(slugs.get(normalize_doc_url(e["url"]), "?"))
    return [str(idx) if idx is not None else _ref(e) for e, idx in zip(entries, doc_of)]


def _ranked_entries(entries: list[dict], query: str, limit: int, keys: list) -> list:
    """``search_index_entries`` of *entries*, one row per page: an entry
    whose ``keys[i]`` an entry ranked above it already has (``llms.txt``
    lists some pages twice, e.g. under two headings) is dropped before
    *limit* is applied, so the copy neither repeats the row nor takes the
    place of the next page. A key of ``None`` is never a duplicate."""
    seen = set()
    rows = []
    for row in search_index_entries(entries, query, limit=len(entries)):
        key = keys[row[1]]
        if key is not None:
            if key in seen:
                continue
            seen.add(key)
        rows.append(row)
    return rows[:limit]


# These hints end with a whole command (``_hint_command``, put together like
# the ``Next:`` lines), so the reader replaces its placeholder and adds
# nothing: options added after a fragment such as ``sections -- <slug>`` land
# after "--", where argparse reads them as positionals (exit 2). The
# placeholder, maybe replaced with a ref or a word that starts with "-" (the
# slug of ``docs/-beta.md``), goes after "--", and the value of --page-ref is
# joined to it with "=" (argparse reads ``--page-ref -beta`` as an option
# without its value). The command is the end of the line, not in quotes: a
# shell-quoted path or query in it may hold "'".
_FETCH_ZERO_TIP = ("Tip: try broader keywords, or search page bodies directly (omit --page-ref to "
                   "scan every page — slow on first run): ")
_PAGE_REF_ZERO_TIP = ("Tip: try broader keywords, or search the body of one page "
                      "(this source does not scan every page): ")
_SLUG_REF_NOTE = ("Note: llms-full.txt is not cached yet, so [ref] above is a URL slug, "
                  "not an integer doc_idx. Run 'search' once to populate doc_idx numbering here too, "
                  "or list a slug's sections directly (that fetches llms-full.txt too): ")
# With --file nothing is fetched: no entry matched one of its pages.
_FILE_SLUG_REF_NOTE = "no entry matched a page of --file, so [ref] is a URL slug"


def _fetch_index_from_index(args, profile: dict) -> None:
    fetch = _fetches_pages(profile)
    if fetch:
        # every entry is a page, numbered in llms.txt order; nothing but
        # the index is read
        index_path, entries = _fetch_entry_docs(args, profile)
        refs = [str(i) for i in range(len(entries))]
        joined = True
    else:
        index_path, entries = _load_index(args, profile)
        docs = _cached_docs(args, profile)
        if docs:
            _warn_if_untitled_ratio_high(profile, docs, args.file or _cache_path(args.cache_dir, profile))
        doc_of = _entry_docs(entries, docs, profile)
        refs = _entry_refs(entries, doc_of)
        joined = any(i is not None for i in doc_of)
    if profile["index_group_variants"]:
        items = group_index_variants(entries)
    else:
        items = [{"type": "single", "index": i, "entry": e} for i, e in enumerate(entries)]
    print(f"{_label(profile)} llms.txt Document Index (file: {index_path})")
    print("=" * 60)
    print()
    lines = []
    grouped = 0
    for item in items:
        if item["type"] == "single":
            i = item["index"]
            lines.append((f"[{refs[i]}] {entries[i]['title']}", entries[i]["description"], []))
        else:
            variants = ", ".join(f"{name} [{refs[i]}]" for i, name in item["variants"])
            lines.append((item["base"], item["desc"], [f"    Variants: {variants}"]))
            grouped += len(item["variants"])
    offset, end, limit, paged = _page_window(args, profile, len(lines))
    if args.compact:
        flat = [head + (f" — {extra[0].strip()}" if extra else "") for head, _desc, extra in lines[offset:end]]
        if profile.get("compact_pack"):
            _print_packed(flat)
        else:
            for line in flat:
                print(line)
        print()
    else:
        for head, desc, extra in lines[offset:end]:
            print_entry(head, description=desc, extra_lines=extra)
    if paged:
        # a grouped line holds several documents: the window counts lines
        _print_page_footer(offset, end, limit, len(lines), "entries" if grouped else "documents")
    else:
        print(f"({len(entries)} documents total, {len(lines)} entries shown — {grouped} documents grouped)")
    print()
    # a placeholder the reader replaces, maybe with a ref that starts with
    # "-": the ref goes after "--", the options before it
    if joined:
        next_hint("sections", *(_source_hint_args(args) + corpus_hint_args(args)), "--", "<page_ref>")
        if args.file is None and not fetch:
            print("  (llms-full.txt will be fetched automatically on first use)")
    else:
        next_hint("sections", *(_source_hint_args(args) + corpus_hint_args(args)), "--", "<slug>")
        if args.file is not None:
            print(f"  ({_FILE_SLUG_REF_NOTE})")
        else:
            print("  (llms-full.txt not cached yet, so the bracketed ref above is a")
            print("   URL slug, not an integer doc_idx; run 'search' once to fetch")
            print("   it and get numeric doc_idx here too)")


def _search_index_from_index(args, profile: dict) -> None:
    fetch = _fetches_pages(profile)
    if fetch:
        # the entries are the pages: their numbers are the refs, and no
        # page is fetched (so --show-sections has no headings to show)
        index_path, entries = _fetch_entry_docs(args, profile)
        if not args.query.strip():
            die("query must not be empty")
        docs, doc_of = None, list(range(len(entries)))
        refs = [str(i) for i in doc_of]
        if args.show_sections:
            print("WARNING: --show-sections is ignored: this source fetches each page on demand "
                  "and search-index reads only llms.txt; to list a page's sections: "
                  + _hint_command(args, "sections", "--", "<page_ref>"), file=sys.stderr)
    else:
        index_path, entries = _load_index(args, profile)
        if not args.query.strip():
            die("query must not be empty")
        docs = _cached_docs(args, profile)
        if docs:
            _warn_if_untitled_ratio_high(profile, docs, args.file or _cache_path(args.cache_dir, profile))
        doc_of = _entry_docs(entries, docs, profile)
        refs = _entry_refs(entries, doc_of)
    # a page is one row (its ref names it, joined or not)
    scored = _ranked_entries(entries, args.query, args.limit, refs)
    print(f'Search-index results for "{args.query}" '
          f"({_label(profile)}, source: {profile['name']}, index: {index_path})")
    print("=" * 60)
    print()
    if not scored:
        print("No matching documents found.")
        print()
        print(_fetch_zero_tip(args, profile) if fetch else
              "Tip: try broader keywords, 'search' for an automatic full-text fallback, "
              "or 'search-content' to search bodies directly")
    for score, i, entry in scored:
        extra = [f"    URL: {entry['url']}"]
        if args.show_sections and not fetch and doc_of[i] is not None:
            extra += [f"      - {h}" for h in _headings(docs[doc_of[i]]["body_lines"],
                                                       profile["index_heading_level"])]
        print_entry(f"[{refs[i]}] {entry['title']} (score: {score})",
                    description=entry["description"], extra_lines=extra)
    print(f"({len(scored)} results, {len(entries)} documents searched)")
    print()
    if not any(i is not None for i in doc_of):
        print(_SLUG_REF_NOTE + _hint_command(args, "sections", "--", "<slug>") if args.file is None
              else f"Note: {_FILE_SLUG_REF_NOTE}.")
        print()
    # a placeholder the reader replaces, maybe with a word that starts with
    # "-": the query goes after "--"
    next_hint("search", *(_source_hint_args(args) + corpus_hint_args(args)), "--", '"<query>"')


def _index_candidates(args, profile: dict, docs: list[dict]) -> list[dict]:
    """``search`` with ``rank_from: "index"``: the top ``--top-n`` entries,
    each joined to its page (an entry with no page is skipped, on stderr).
    With ``index_join: "url"`` the join rate is checked first: below 50% of
    the entries the profile or the upstream format is broken (exit 2), below
    80% a warning."""
    _index_path, entries = _load_index(args, profile)
    doc_of = _entry_docs(entries, docs, profile)
    if profile["index_join"] == "url":
        joinable = sum(1 for i in doc_of if i is not None)
        check_join_rate(f"{_label(profile)} index↔full-text", joinable, len(entries),
                        advice=_GUARD_ADVICE)
    results = []
    # one candidate per page; an entry with no page is skipped below
    for score, i, entry in _ranked_entries(entries, args.query, args.top_n, doc_of):
        idx = doc_of[i]
        if idx is None:
            print(f"  (skip: no full-text for {entry['url']})", file=sys.stderr)
            continue
        results.append({"doc_idx": idx, "index_score": score, "body_hits": _body_hits(args, docs[idx]),
                        "body_only": False, "title": entry["title"], "url": entry["url"]})
    return results


# ---------------------------------------------------------------------------
# Per-page fetch engine (body "fetch")
# ---------------------------------------------------------------------------

def _fetches_pages(profile: dict) -> bool:
    return profile.get("body") == "fetch"


def _fetch_zero_tip(args, profile: dict) -> str:
    """The zero-hit ``Tip:`` of ``search-index`` / ``search`` on a ``body:
    "fetch"`` source and its ``search-content`` command: over one page where
    the source does not scan every page."""
    if profile.get("search_content_needs_page_ref"):
        return _PAGE_REF_ZERO_TIP + _hint_command(args, "search-content", "--page-ref=<page_ref>",
                                                  "--", '"<query>"')
    return _FETCH_ZERO_TIP + _hint_command(args, "search-content", "--", '"<query>"')


_ROBOTS_LOCK = threading.Lock()


def _robots_rules(args, profile: dict, origin: str) -> list | str:
    """The rules of *origin*'s ``robots.txt`` for this loader, read once per
    run (and kept in the page cache for ``--max-age``); the reason as a string
    when it could not be read. RFC 9309: a 4xx means no restrictions, an
    unreachable file means nothing may be fetched. An HTML answer is a site's
    page for a missing file, so it counts as the 404 it stands for. The lock
    keeps ``search``'s workers from fetching it twice."""
    with _ROBOTS_LOCK:
        known = args.__dict__.setdefault("robots_rules", {})
        if origin not in known:
            url = origin + "/robots.txt"
            try:
                path = fetch_url(url, _page_cache_path(args.cache_dir, profile, url), user_agent=USER_AGENT,
                                 timeout=30, max_age=args.max_age, raise_on_error=True)
                known[origin] = parse_robots("".join(load_lines(path)), USER_AGENT)
            except FetchError as e:
                missing = (isinstance(e.cause, urllib.error.HTTPError) and 400 <= e.cause.code < 500
                           or isinstance(e.cause, NotTextError))
                known[origin] = [] if missing else str(e.cause)
        return known[origin]


def _robots_refusal(args, profile: dict, url: str) -> str | None:
    """Why *url* must not be fetched, or ``None`` when the ``robots.txt`` of its
    host lets this loader fetch it. A site that forbids the URL and a file that
    could not be read stop the fetch alike, and read differently: the second
    says nothing about what the site allows, and may pass on a later run.
    A URL whose host ``urlsplit`` rejects (a bracketed host that is not an
    IPv6 address, such as ``https://[name].example.com/``, an unbalanced
    ``[`` or ``]``, or a host with a character that NFKC turns into one of
    ``/?#@:``) names no ``robots.txt`` to read, so it is refused too: one
    such ``llms.txt`` entry is one failed fetch, not the end of the command."""
    try:
        parts = urlsplit(url)
    except ValueError as e:
        return f"the host of the URL cannot be read ({e}), so there is no robots.txt to check and it is not fetched"
    origin = f"{parts.scheme}://{parts.netloc}"
    rules = _robots_rules(args, profile, origin)
    if isinstance(rules, str):
        return f"could not read {origin}/robots.txt ({rules}), so nothing is fetched from that host for now"
    if robots_allows(rules, (parts.path or "/") + (f"?{parts.query}" if parts.query else "")):
        return None
    return f"robots.txt disallows {url}"


def _polite_fetch(args, profile: dict, url: str, cache_path: str, *, timeout: int,
                  raise_on_error: bool = False) -> str:
    """``fetch_url``, and with ``respect_robots`` nothing ``robots.txt``
    disallows is requested, a redirect's target included (Amp sends an unknown
    path to /auth/, which its robots.txt disallows). A file the cache serves
    costs no request, so ``robots.txt`` is not read for it. A refusal is a
    failed fetch: it may answer with the stale copy of this URL, never with a
    cache whose sidecar names another URL (``fetch_url``)."""
    check = None
    if profile.get("respect_robots"):
        def check(target):
            return _robots_refusal(args, profile, target)
        if cached_if_fresh(cache_path, args.max_age, url) is None:
            refusal = check(url)
            if refusal:
                return _handle_fetch_failure(url, cache_path, OSError(refusal), raise_on_error,
                                             cache_usable=not _meta_names_other_url(_load_fetch_meta(cache_path), url))
    return fetch_url(url, cache_path, user_agent=USER_AGENT, timeout=timeout, max_age=args.max_age,
                     raise_on_error=raise_on_error, redirect_check=check)


def _refuse_file(args, profile: dict) -> None:
    """``--file`` is a local ``llms-full.txt``, which a ``body: "fetch"``
    source does not have."""
    if args.file is not None:
        die(f"--source {args.source} has no llms-full.txt (body \"fetch\": each page is fetched "
            f"from its llms.txt entry), so --file does not apply; pass a local copy of "
            f"{profile['index_url']} with --index-file instead", code=2)


def _fetch_entry_docs(args, profile: dict) -> tuple[str, list[dict]]:
    """``(index path, pages)`` of a ``body: "fetch"`` source: one page per
    ``llms.txt`` entry, numbered in ``llms.txt`` order (so the page numbers
    are the entries' own, as ``parse-firebase.py`` numbers them). A page's
    ``body_lines`` stays ``None`` until it is fetched."""
    _refuse_file(args, profile)
    index_path, entries = _load_index(args, profile)
    level = 1 if profile["min_heading_level"] == 1 else None
    return index_path, [{"title": e["title"], "url": e["url"], "description": e["description"],
                         "body_lines": None, "min_level": level} for e in entries]


def _fetch_page(args, profile: dict, url: str, *, timeout: int, raise_on_error: bool = False) -> str:
    """Cache path of the page at *url*, fetched unless the page cache serves
    it (``--max-age`` as for the other files)."""
    return _polite_fetch(args, profile, url, _page_cache_path(args.cache_dir, profile, url),
                         timeout=timeout, raise_on_error=raise_on_error)


def _page_lines(profile: dict, path: str) -> list[str]:
    """The cached page at *path*, read as ``split_documents`` reads a page of
    an ``llms-full.txt`` (``drop_lines``, then ``heading_line_pattern``)."""
    lines = load_lines(path)
    if profile["drop_lines"]:
        lines = _drop_boilerplate(lines, profile["drop_lines"])
    if profile["heading_line_pattern"] is not None:
        lines = _promote_heading_lines(lines, profile["heading_line_pattern"])
    return lines


def _with_body(profile: dict, doc: dict, path: str) -> dict:
    return dict(doc, body_lines=_page_lines(profile, path))


def _fetch_pages_concurrently(args, profile: dict, indexed_urls) -> tuple[dict, list]:
    """Fetch the ``(idx, url)`` pages ``page_fetch_workers`` at a time, each
    with ``page_fetch_timeout``: ``({idx: cache path}, [(idx, url, error)])``.
    A page that fails with no cache to fall back to is skipped, not fatal
    (one dead link must not cost the other candidates; with
    ``respect_robots``, neither must one whose host cannot be read:
    ``_robots_refusal`` refuses it as a failed fetch). Threads: each fetch
    waits on the network. Only ``search`` uses this, on its bounded ``--top-n``
    candidates; ``search-content`` fetches one page at a time so that its
    results print as each page completes (``_search_content_fetch``). A URL
    that two entries share (``llms.txt`` lists it twice) is fetched once and
    its result given to each of them."""
    paths: dict = {}
    skipped: list = []
    idxs_of: dict = {}
    for idx, url in indexed_urls:
        idxs_of.setdefault(url, []).append(idx)

    def fetch_one(url: str):
        try:
            return url, _fetch_page(args, profile, url, timeout=profile["page_fetch_timeout"],
                                    raise_on_error=True), None
        except FetchError as e:
            return url, None, e.cause

    with concurrent.futures.ThreadPoolExecutor(max_workers=profile["page_fetch_workers"]) as pool:
        futures = [pool.submit(fetch_one, url) for url in idxs_of]
        for future in concurrent.futures.as_completed(futures):
            url, path, error = future.result()
            for idx in idxs_of[url]:
                if error is None:
                    paths[idx] = path
                else:
                    skipped.append((idx, url, error))
    # completion order is not reproducible: report in page order
    skipped.sort(key=lambda s: s[0])
    return paths, skipped


def _print_skip(url: str, error) -> None:
    print(f"(skip: fetch failed {url}: {error})", file=sys.stderr)


def _skipped_line(count: int) -> None:
    if count:
        print(f"({count} documents skipped — fetch failed, see stderr)")


def _fetch_search_results(args, profile: dict) -> tuple:
    """``_search_results`` of a ``body: "fetch"`` source: the top ``--top-n``
    entries by title/description, their pages fetched at once
    (``_fetch_pages_concurrently``) and searched. Nothing else is fetched: no
    candidate means no page fetch, and there is no full-corpus fallback (it
    would fetch every page)."""
    index_path, docs = _fetch_entry_docs(args, profile)
    if not args.query.strip():
        die("query must not be empty")
    scored = search_index_entries(docs, args.query, limit=args.top_n)
    paths, skipped = _fetch_pages_concurrently(args, profile, [(i, docs[i]["url"]) for _s, i, _e in scored])
    for _idx, url, error in skipped:
        _print_skip(url, error)
    results = []
    for score, i, entry in scored:
        if i in paths:
            results.append({"doc_idx": i, "index_score": score,
                            "body_hits": _body_hits(args, _with_body(profile, docs[i], paths[i])),
                            "body_only": False, "title": entry["title"], "url": entry["url"]})
    results.sort(key=lambda r: search_rank_key(r, include_changelog_priority=args.include_changelog_priority))
    return profile, index_path, docs, results, True, len(skipped)


def _search_content_fetch(args, profile: dict) -> None:
    """``search-content`` of a ``body: "fetch"`` source: the ``--page-ref``
    page, else every page, fetched one at a time in ``llms.txt`` order, each
    page's hits printed (and flushed) as soon as it is searched. Not a thread
    pool: over every page of the index (thousands) a pool prints nothing until
    every fetch is done, and a few slow dead links can outlast the caller's
    timeout before the first result shows. For the same reason the pages are
    not ranked (``--include-changelog-priority`` has no effect): ranking needs
    every page first. A page that cannot be fetched is skipped and counted."""
    index_path, docs = _fetch_entry_docs(args, profile)
    if not args.query.strip():
        die("query must not be empty")
    if args.page_ref is not None:
        targets = [_resolve_ref(profile, docs, args)]
    else:
        if profile["search_content_needs_page_ref"]:
            # the query of this run is known: only the page is left to put in.
            # A query with a newline (or another unprintable character) would
            # split the line, so that one stays a placeholder
            query = shlex.quote(args.query) if args.query.isprintable() else '"<query>"'
            die(f"--source {args.source} fetches only the pages a command needs, so 'search-content' "
                f"does not scan all its {len(docs)} pages: use 'search' (fetches the top candidates), "
                f"or give --page-ref (see 'search-index'): "
                + _hint_command(args, "search-content", "--page-ref=<page_ref>", "--", query),
                code=2)
        targets = range(len(docs))
        if len(docs) > profile["search_content_warn_pages"]:
            print(f"WARNING: --page-ref not given. About to fetch and search all {len(docs)} pages "
                  f"on demand (may be slow on first run; subsequent runs use cache). "
                  f"Use --page-ref to restrict.", file=sys.stderr)
    if args.include_changelog_priority:
        print("WARNING: --include-changelog-priority has no effect here: pages are fetched and "
              "printed one at a time in llms.txt order", file=sys.stderr)
    print(f'Search-content results for "{args.query}" '
          f"({_header_source(profile, index_path)}; {len(targets)} documents)")
    print("=" * 60)
    print()
    total = matched = printed = 0
    skipped = []
    searched = []
    shown = []
    for idx in targets:
        d = docs[idx]
        try:
            path = _fetch_page(args, profile, d["url"], timeout=profile["page_fetch_timeout"],
                               raise_on_error=True)
        except FetchError as e:
            skipped.append(idx)
            _print_skip(e.url, e.cause)
            continue
        searched.append(path)
        hits = _body_hits(args, _with_body(profile, d, path))
        if hits["total_matches"] == 0:
            continue
        total += hits["total_matches"]
        matched += 1
        if printed >= args.limit:
            continue
        printed += 1
        shown.append((idx, hits, ()))
        print_page_hits(f"[{idx}] {d['title'] or '(untitled)'}", hits, noun="document",
                        extra_lines=_url_line(d), anchor_for=_anchor_for(profile, d),
                        show_overflow=profile["show_overflow"])
        sys.stdout.flush()
    if skipped and not searched:
        # nothing was read: a zero-hit report would count no page and call
        # the terms "not in this corpus" (as sections / content, exit 1)
        what = (f"the --page-ref {args.page_ref} page" if args.page_ref is not None
                else f"any of the {len(skipped)} pages")
        die(f"could not fetch {what} (no cache either, see the skip lines above); nothing was searched")
    if total == 0:
        print("No matching content found.")
        print()
        print("Tip: use 'search-index' first, then pass the top page number to --page-ref")
    else:
        print(f"({total} hits across {matched}/{len(targets)} documents, showing top {printed})")
    _skipped_line(len(skipped))
    print()
    if total == 0:
        # only the pages fetched can be counted (from the page cache, not
        # the network)
        render_zero_hits(args.query, (_page_lines(profile, p) for p in searched), subcommand="search-content",
                         hint_args=_source_hint_args(args) + corpus_hint_args(args),
                         index_hint_args=(None if _no_index_hint(args, profile)
                                          else _source_hint_args(args) + corpus_hint_args(args)), scope="documents",
                         restricted_to=args.page_ref, restricted_only=args.page_ref is not None,
                         can_drop_page_ref=not profile["search_content_needs_page_ref"])
        return
    render_next_content(hit_candidates(shown), hint_args=_source_hint_args(args) + corpus_hint_args(args),
                        query=args.query, one_page=args.page_ref is not None)


def _fetch_page_view(args, profile: dict) -> tuple[dict, list[dict], PageView]:
    """``sections`` / ``content`` of a ``body: "fetch"`` source: the one page
    ``page_ref`` names, fetched (exit 1 when that fails with no cache)."""
    _index_path, docs = _fetch_entry_docs(args, profile)
    idx = _resolve_ref(profile, docs, args)
    d = docs[idx]
    path = _fetch_page(args, profile, d["url"], timeout=120)
    return profile, docs, PageView(
        idx=idx,
        title=d["title"] or "(untitled)",
        body_lines=_page_lines(profile, path),
        header_lines=[f"  URL: {d['url']}", f"  Cache: {path}"],
        min_level=d["min_level"],
        protect_tables=None if profile.get("protect_tables", True) else False,
        meta={"source": d["url"] or None},
    )


def _zero_hit_texts(profile: dict, docs: list[dict]) -> tuple:
    """``(texts, scope)`` that a zero-hit ``search`` counts the query terms
    in: the page bodies, or for ``body: "fetch"`` (no page was fetched) the
    entries' titles and descriptions."""
    if _fetches_pages(profile):
        return (f"{d['title']} {d['description']}" for d in docs), "index entries (title/description)"
    return (d["body_lines"] for d in docs), "documents"


def _page_window(args, profile: dict, total: int) -> tuple[int, int, int, bool]:
    """``(offset, end, limit, paged)`` of ``fetch-index``: ``--offset`` /
    ``--limit`` (``--limit`` defaults to the profile's ``index_page_size``;
    0 or less = all). *paged* is false when every entry is listed from the
    first, and the listing is then printed as before the options existed."""
    offset = max(0, args.offset)
    limit = args.limit if args.limit is not None else (profile.get("index_page_size") or 0)
    end = total if limit <= 0 else min(offset + limit, total)
    return offset, end, limit, offset > 0 or end < total


def _print_page_footer(offset: int, end: int, limit: int, total: int, unit: str) -> None:
    """The count line of a paged listing, and the options for the next page
    (to add to the same command: a later ``--offset`` / ``--limit`` wins)."""
    print(f"({max(end - offset, 0)} of {total} {unit} shown, offset={offset})")
    if end < total:
        print(f"  Next page: --offset {end} --limit {limit}")


def _source_hint_args(args, source: str | None = None) -> tuple:
    """``--source`` is echoed unless a ``members`` search leaves it to each page (below). An
    explicit sources file (``--sources-file`` or ``$LLMS_DOCS_SOURCES_FILE``)
    is echoed as ``--sources-file`` too: the hint may run in a shell without
    that env var, where the same name could resolve to a bundled preset —
    another corpus — instead of failing.

    *source* names the source in place of ``--source``. A ``search`` on a
    ``members`` alias (``args.members``) passes the member a hint is for;
    without one it leaves ``--source`` out, for the caller to put each
    page's own ``--source`` next to its number (the alias opens no page)."""
    if source is not None:
        out = ["--source", shlex.quote(source)]
    elif getattr(args, "members", None):
        out = []
    else:
        out = ["--source", shlex.quote(args.source)]
    if args.sources_file_explicit:
        out += ["--sources-file", shlex.quote(args.sources_file)]
    if getattr(args, "index_file", None) is not None:
        out += ["--index-file", shlex.quote(args.index_file)]
    return tuple(out)


def _hint_command(args, subcommand: str, *words: str) -> str:
    """The whole command a hint names in its text, put together like the
    ``Next:`` lines (``hint_command`` is what ``next_hint`` prints): the
    script, *subcommand*, this run's ``--source`` and corpus options right
    after it, then *words*: ``--page-ref=<page_ref>`` when the hint has it,
    ``--`` and the placeholder (or the query) after it."""
    return hint_command(subcommand, *(_source_hint_args(args) + corpus_hint_args(args)), *words)


def _no_index_hint(args, profile: dict) -> bool:
    """A zero-hit report (``render_zero_hits``) offers no ``search-index``
    line (``index_hint_args=None``): with ``--file`` and no ``--index-file``,
    a ``rank_from: "index"`` source's ``search-index`` has no llms.txt to
    rank and exits 1 (``_load_index``), so the line would not run."""
    return args.file is not None and args.index_file is None and profile["rank_from"] == "index"


def _ref_url_key(url: str, suffix: str | None) -> str:
    """A URL as page references compare it: query, fragment, a trailing ``/``,
    *suffix* (``.md.txt``) and ``.md`` removed. Both the page's URL and the
    reference go through this, so a URL copied from the listing and the page's
    human-facing URL name the same page."""
    u = url.split("#", 1)[0].split("?", 1)[0].rstrip("/")
    if suffix and u.endswith(suffix):
        u = u[:-len(suffix)]
    return normalize_doc_url(u)


def _ref_url_key_with_query(url: str, suffix: str | None) -> str:
    """``_ref_url_key`` that keeps the query: to choose, among the pages a
    URL reference matches, the one whose query is the reference's too
    (``?surface=cli`` / ``?surface=api``)."""
    base, sep, query = url.split("#", 1)[0].rstrip("/").partition("?")
    return _ref_url_key(base, suffix) + sep + query


# How the error for an empty page_ref names each form.
_PAGE_REF_FORM_WORDS = {"int": "integer index", "url": "full URL", "slug": "URL slug",
                        "title": "title substring", "url_substring": "URL substring"}


def _resolve_page_ref(docs: list[dict], page_ref: str, retry=None,
                      forms: tuple = _DEFAULT_PAGE_REF_FORMS, strip_suffix: str | None = None) -> int:
    """Resolve *page_ref* by the profile's ``page_ref_forms``, in that order:

    * ``int``: a document index
    * ``url``: a full ``http(s)://`` URL, compared normalised (see
      ``_ref_url_key``); of the pages with that URL, those whose query
      is the reference's too, else those with no query (of several, the
      first when they are copies of one page, else they are listed:
      ``_url_page``), else (for a reference with no query) the first. No
      match ends the search
      (``No page found for URL``): a URL names one page, and a later form
      (``title`` / ``url_substring``) would take a URL that is one letter
      short for the longer page it is a substring of
    * ``slug``: the end of the URL (``hooks``, ``agent-sdk/hooks``). One page
      wins; of several, the one at exactly ``/<lang>/<slug>`` wins (the
      others are named); else the candidates are listed. The suffix comes
      off the reference too (``overview.md.txt`` is ``overview``)
    * ``title`` / ``url_substring``: a unique case-insensitive substring of the
      title / URL; several matches are listed (``_die_ambiguous_substring``)

    A form that matches several pages stops the search, with one exception:
    a ``title`` that is part of several titles goes on to a ``slug`` listed
    after it, and opens the one page that form opens (``_title_to_slug``;
    ai-sdk's ``openai`` is part of eight titles, and one URL ends in it).
    """
    if not page_ref:
        words = [_PAGE_REF_FORM_WORDS[f] for f in forms]
        die("page_ref required: " + (", ".join(words[:-1]) + " or " if len(words) > 1 else "") + words[-1])
    is_url = re.match(r"https?://", page_ref) is not None
    for form in forms:
        if form == "int":
            try:
                idx = int(page_ref)
            except ValueError:
                continue
            if 0 <= idx < len(docs):
                return idx
            die_index_out_of_range(idx, len(docs))
        elif form == "url":
            if not is_url:
                continue
            target = _ref_url_key(page_ref, strip_suffix)
            found = [(i, d["url"]) for i, d in enumerate(docs)
                     if d["url"] and _ref_url_key(d["url"], strip_suffix) == target]
            if found:
                # the page whose query is the reference's too; else the page
                # with no query (``api?id=strings`` is a place in the one
                # ``api`` page); of several, the first only when they are
                # copies (one URL can head the same page twice upstream),
                # else the candidates are listed (one URL can also head two
                # different pages: ``_url_page``); else, for a reference with
                # no query, the first page. A query no page has
                # (``?surface=web`` with cli and api pages) names no page:
                # opening another query's page would be silently wrong
                raw = _ref_url_key_with_query(page_ref, strip_suffix)
                exact = [i for i, u in found if _ref_url_key_with_query(u, strip_suffix) == raw]
                if exact:
                    return _url_page(docs, exact, page_ref, retry)
                bare = [i for i, u in found if "?" not in u.split("#", 1)[0]]
                if bare:
                    return _url_page(docs, bare, page_ref, retry)
                if "?" not in page_ref.split("#", 1)[0]:
                    return found[0][0]
            die(f"No page found for URL: {page_ref}")
        elif form == "slug":
            slug, found = _slug_pages(docs, page_ref, strip_suffix)
            chosen = _slug_choice(found, slug)
            if chosen is not None:
                if len(found) > 1:
                    note_other_candidates(slug, chosen, found, retry)
                return chosen
            if found:
                die_ambiguous_page("slug", page_ref, found, retry)
        else:
            field_name = "title" if form == "title" else "url"
            needle = page_ref.lower()
            # a title whose heading carried an id (``_split_title_id``) is
            # matched as written, which also holds the title without it: a
            # page_ref taken from either finds the page it did before
            found = [(i, d) for i, d in enumerate(docs) if d[field_name] and needle in (
                d.get("raw_title", d["title"]) if form == "title" else d["url"]).lower()]
            if len(found) == 1:
                if form == "title":
                    _note_slug_page_shadowed(docs, page_ref, found[0][0], forms, strip_suffix, retry)
                return found[0][0]
            if len(found) > 1:
                found = _likely_first(docs, found, page_ref, strip_suffix)
                if form == "title" and "slug" in forms[forms.index("title") + 1:]:
                    chosen = _title_to_slug(docs, found, page_ref, strip_suffix, retry)
                    if chosen is not None:
                        return chosen
                _die_ambiguous_substring(field_name, page_ref, found, forms, strip_suffix, retry)
    # a profile that also takes a title (ai-sdk) cannot tell a slug from a
    # title that matched nothing: "for slug" would misname the latter
    if "slug" in forms and not is_url and not {"title", "url_substring"} & set(forms):
        die(f"No page found for slug: {page_ref}")
    die(f"No document found for: {page_ref}")
    return -1


def _slug_pages(docs: list[dict], page_ref: str, strip_suffix: str | None) -> tuple[str, list]:
    """*page_ref* as the ``slug`` form reads it (the slashes around it and
    *strip_suffix* off) and the pages whose URL ends in it at a segment
    boundary: ``(slug, [(idx, url), ...])`` in page order. No pages for a full
    URL or an empty slug (the form does not apply)."""
    slug = page_ref.strip("/")
    if strip_suffix and slug.endswith(strip_suffix):
        slug = slug[:-len(strip_suffix)]
    if not slug or re.match(r"https?://", page_ref):
        return slug, []
    pattern = re.compile(rf"/{re.escape(slug)}/?$")
    return slug, [(i, d["url"]) for i, d in enumerate(docs)
                  if d["url"] and pattern.search(_ref_url_key(d["url"], strip_suffix))]


def _slug_choice(found: list, slug: str) -> int | None:
    """The page the ``slug`` form opens of the pages *found* by
    ``_slug_pages``: the only one, else the one at exactly ``/<lang>/<slug>``;
    ``None`` when there is none, or several and none of them is that page."""
    if len(found) == 1:
        return found[0][0]
    if len(found) > 1:
        # prefer_lang_exact reads the raw page URL, suffix and all, so
        # a page whose URL carries page_url_strip_suffix is never
        # "exactly /<lang>/<slug>" and such candidates are listed.
        # Kept so on purpose: stripping the suffix there would read
        # firebase's /docs/ml/… as a language and send refs its old
        # parser stopped as ambiguous to the ml/ page.
        preferred = prefer_lang_exact(found, slug)
        if len(preferred) == 1:
            return preferred[0][0]
    return None


def _url_is_ref(url: str | None, page_ref: str, strip_suffix: str | None) -> bool:
    """True when *page_ref* is a full ``http(s)://`` URL (as the ``url`` form
    takes one) and *url* is that URL: compared as the ``url`` form compares
    them (``_ref_url_key``), and case-insensitively, as the substring forms
    read a reference. Other URLs can hold the whole of it
    (``https://nextjs.org/docs/app/guides`` is part of 80 longer URLs), and
    then the ``url_substring`` form matches them all."""
    return (bool(url) and re.match(r"https?://", page_ref) is not None
            and _ref_url_key(url, strip_suffix).lower() == _ref_url_key(page_ref, strip_suffix).lower())


def _likely_first(docs: list[dict], found: list, page_ref: str, strip_suffix: str | None) -> list:
    """*found* (``[(idx, doc), ...]`` of a title or URL substring, in page
    order) with the pages the reference most likely names first: a title
    that is the reference (case-insensitively, as written or without its
    heading id), then a URL that ends in it (as the ``slug`` form reads it)
    or, for a full URL, a URL that is it (``_url_is_ref``), then the rest;
    each group in page order. The ambiguity error cuts the list, and in page
    order the page titled ``tool`` was the 42nd, and the page at
    ``https://nextjs.org/docs/app/guides`` the 23rd of the 81 pages whose URL
    holds it."""
    needle = page_ref.lower()
    tails = {i for i, _url in _slug_pages(docs, page_ref, strip_suffix)[1]}

    def group(item) -> int:
        i, d = item
        if needle in {(d["title"] or "").lower(), (d.get("raw_title") or "").lower()}:
            return 0
        return 1 if i in tails or _url_is_ref(d["url"], page_ref, strip_suffix) else 2

    return sorted(found, key=group)


# How many candidates an ambiguous title / URL error lists.
AMBIGUOUS_LIMIT = 20


def _die_ambiguous_substring(field_name: str, page_ref: str, found: list, forms: tuple,
                             strip_suffix: str | None = None, retry=None) -> None:
    """The ambiguity error of the ``title`` / ``url_substring`` forms: the
    first ``AMBIGUOUS_LIMIT`` of *found* (in ``_likely_first`` order), each
    with its command, and when that is not all of them, a line with how many
    matched and how to name one of the others. A full URL that is the URL of
    one of them (``_url_is_ref``) is already the whole of it, and the other
    URLs hold it: the line says so and asks for a page number rather than for
    more of the URL or the full URL."""
    rows = [(i, d["title"] + (f" ({d['url']})" if d["url"] else "")) for i, d in found[:AMBIGUOUS_LIMIT]]
    if field_name == "title":
        ways = ["more of the title"]
        if any(d["url"] for _i, d in found):
            if {"slug", "url_substring"} & set(forms):
                ways.append("a longer URL tail")
            if {"url", "url_substring"} & set(forms):
                ways.append("the full URL")
    elif any(_url_is_ref(d["url"], page_ref, strip_suffix) for _i, d in found):
        ways = []
    else:
        ways = ["more of the URL", "the full URL"]
    if ways:
        narrow = "pass " + (", ".join(ways[:-1]) + ", or " + ways[-1] if len(ways) > 1 else ways[0])
    else:
        narrow = "other URLs contain this whole URL, so pass a page number"
    die_ambiguous_page(f"{field_name} substring", page_ref, rows, retry, total=len(found), narrow=narrow)


def _title_to_slug(docs: list[dict], found: list, page_ref: str, strip_suffix: str | None, retry=None) -> int | None:
    """``page_ref_forms`` with ``slug`` after ``title`` (ai-sdk): *page_ref*
    is part of several titles (*found*, in ``_likely_first`` order), so the
    ``slug`` form reads it instead, and the one page that form opens (the one
    whose URL ends in the reference, or of several the one at exactly
    ``/<lang>/<slug>``) is opened. ``openai`` is part of eight titles of the
    AI SDK (OpenAI Compatible, Azure OpenAI, ...), and the URL of one page
    ends in ``/openai``. A stderr Note says how many titles matched and names
    the others (up to five), with the command for the first; when several
    URLs end in it, the slug form's Note follows. ``None`` when
    the slug form opens no page (no URL ends in the reference, or several
    do): the titles are listed then, as before. The exception to "a form that
    matches several pages stops the search" is this step only."""
    slug, pages = _slug_pages(docs, page_ref, strip_suffix)
    chosen = _slug_choice(pages, slug)
    if chosen is None:
        return None
    others = [(i, d) for i, d in found if i != chosen]
    listed = ", ".join(f"[{i}] {d['url'] or d['title']}" for i, d in others[:5])
    more = f" (and {len(others) - 5} more)" if len(others) > 5 else ""
    tail = f" For [{others[0][0]}]: {retry(others[0][0])}" if retry is not None else ""
    print(f"Note: '{page_ref}' is part of {len(found)} titles, and the URL of [{chosen}] ends in it; "
          f"opened [{chosen}]. The other titles: {listed}{more}.{tail}", file=sys.stderr)
    if len(pages) > 1:  # the slug form's Note on the other URLs that end in it
        note_other_candidates(slug, chosen, pages, retry)
    return chosen


def _note_slug_page_shadowed(docs: list[dict], page_ref: str, chosen: int, forms: tuple,
                             strip_suffix: str | None, retry=None) -> None:
    """A title that matched one page ahead of the slug form (``title`` comes
    first in ai-sdk's ``page_ref_forms``) hides the page whose URL ends in
    the reference: ``acp`` is a substring of the title "ACP (Agent Client
    Protocol)", so it never reaches ``providers/ai-sdk-harnesses/acp`` (and
    when the matched page's URL ends in ``/acp`` too, the slug form would have
    listed both). When another page's URL ends in the reference, name that
    page and its command on stderr. The result and the exit code stay as
    they were."""
    if "slug" not in forms:
        return
    others = [(i, u) for i, u in _slug_pages(docs, page_ref, strip_suffix)[1] if i != chosen]
    if not others:
        return
    listed = ", ".join(f"[{i}] {u}" for i, u in others)
    tail = f" For [{others[0][0]}]: {retry(others[0][0])}" if retry is not None else ""
    print(f"Note: '{page_ref}' matched the title of [{chosen}], and the URL of {listed} also ends in it; "
          f"opened [{chosen}].{tail}", file=sys.stderr)


def _copies(docs: list[dict], pages: list[int]) -> bool:
    """True when the *pages* (indexes into *docs*) read the same: one page
    the upstream file heads more than once under one URL."""
    body = docs[pages[0]]["body_lines"]
    return all(docs[i]["body_lines"] == body for i in pages[1:])


def _url_page(docs: list[dict], pages: list[int], page_ref: str, retry=None) -> int:
    """Of the *pages* a URL page_ref matches, the one it opens: the first
    when they are copies of one page (the same body: Claude Code's
    llms-full.txt heads a few pages twice), else none: the candidates are
    listed (exit 1). One URL can also head different pages (learn.chatgpt.com
    lists "Command line options" and "Slash commands in Codex CLI" under the
    same ``developer-commands.md?surface=cli``), and opening the first of
    them would show another page than the one the URL was taken from."""
    if _copies(docs, pages):
        return pages[0]
    rows = [(i, f"{docs[i]['title'] or '(untitled)'} ({docs[i]['url']})") for i in pages[:AMBIGUOUS_LIMIT]]
    die_ambiguous_page("URL", page_ref, rows, retry, total=len(pages),
                       narrow="the pages share this URL, so pass a page number")
    return -1


def _resolve_ref(profile: dict, docs: list[dict], args) -> int:
    """``_resolve_page_ref`` with the profile's page reference keys."""
    return _resolve_page_ref(docs, args.page_ref, _page_ref_retry(args),
                             profile["page_ref_forms"], profile["page_url_strip_suffix"])


def _heading_rows(body_lines: list[str], depth: int) -> list[tuple[int, str]]:
    """``(level, text)`` of the headings from H1 to H<depth> outside code
    blocks. The text is the heading's without its explicit id
    (``split_heading_id``), as ``extract_sections`` titles it."""
    fence = FenceTracker()
    out = []
    for line in body_lines:
        was = fence.in_fence
        fence.update(line)
        if was or fence.in_fence:
            continue
        m = re.match(r"^(#{1,%d})\s+(.+)" % depth, line)
        if m:
            out.append((len(m.group(1)), split_heading_id(m.group(2).strip())[0]))
    return out


def _headings(body_lines: list[str], depth: int) -> list[str]:
    """The headings the index reads, as ``--show-sections`` lists them: H1 to
    H<depth> (the profile's ``index_heading_level``) outside code blocks."""
    return [text for _level, text in _heading_rows(body_lines, depth)]


def _anchor_for(profile: dict, doc: dict):
    """``anchor_for`` of the hit renderers under ``anchor_style``: the leaf
    title of a ``Section:`` line -> `` [<page URL>#<anchor>]``. The page URL
    is the human-facing one: ``#…``, a trailing ``/``,
    ``page_url_strip_suffix`` (``.md.txt``) and ``.md`` removed (a fragment
    on a raw fetch URL resolves to nothing). The query stays: pages that
    differ only by it (``?surface=cli`` / ``?surface=ide``) are different
    pages, and the anchor's URL passed back as a ``url`` page ref has to
    reach the page the hit came from. ``None`` (no anchors) without the key
    or without an absolute page URL."""
    style = profile["anchor_style"]
    if style is None or not re.match(r"https?://", doc["url"] or ""):
        return None
    url = _ref_url_key_with_query(doc["url"], profile["page_url_strip_suffix"])
    # a heading's own id (``{#token-usage}``) is its anchor, else a slug of the title
    return lambda title, anchor_id=None: section_url_anchor(url, title, style=style, anchor_id=anchor_id)


# A Markdown link target in parentheses: an absolute URL or a root-relative
# path (the pattern ``parse-claude-docs.py`` annotates).
_DOC_LINK_RE = re.compile(r'\((https?://[^\s)]+|/[^\s)]+)\)')
_ORIGIN_RE = re.compile(r"^https?://[^/?#]+")


def _link_resolver(profile: dict, docs: list[dict], self_idx: int):
    """``link target -> page index | None`` for the links on page *self_idx*,
    under ``link_annotations``. A link is joined to a page as a
    ``rank_from: "index"`` entry with the same URL is (``_join_url_page``),
    so the number is the one the listings print for that page and opens the
    page the link points at (of two pages one URL heads, which read the
    same, the last, as ``parse-claude-docs.py`` annotates). A root-relative
    path is read on the page's own host (the profile's ``url`` host for a
    page with no absolute URL) and, failing that, under each
    ``link_path_aliases`` pair (``/en/x`` for ``/docs/en/x`` and back; an
    absolute URL names its page by itself). ``None`` for a link to no page,
    to a page whose URL is this page's, or of another form (``beta``,
    ``./beta``: relative to a path the corpus does not keep)."""
    suffix = profile["page_url_strip_suffix"]
    pages: dict = {}
    for i, d in enumerate(docs):
        if d["url"]:
            pages.setdefault(_ref_url_key(d["url"], suffix), []).append(i)
    own = docs[self_idx]["url"] or ""
    origin = _ORIGIN_RE.match(own) or _ORIGIN_RE.match(profile["url"])
    own_key = _ref_url_key_with_query(own, suffix)

    def resolve(target: str) -> int | None:
        if re.match(r"https?://", target):
            urls = [target]
        else:
            urls = [origin.group(0) + target]
            for a, b in profile["link_path_aliases"]:
                for old, new in ((a, b), (b, a)):
                    if target.startswith(old):
                        urls.append(origin.group(0) + new + target[len(old):])
        for url in urls:
            found = pages.get(_ref_url_key(url, suffix))
            if found:
                idx = _join_url_page(found, docs, url, suffix)
                # the page itself, or a copy of it under the same URL
                if idx is None or _ref_url_key_with_query(docs[idx]["url"], suffix) == own_key:
                    return None
                return idx
        return None

    return resolve


def annotate_doc_links(content: str, resolve) -> str:
    """Append `` → [doc_idx N]`` after each Markdown link whose target
    *resolve* maps to page N. Lines in code fences and table rows are left
    as they are (the annotation would change code or break the table); the
    output is that of ``parse-claude-docs.py``."""
    out = []
    fence = FenceTracker()
    for line in content.split("\n"):
        was_in_fence = fence.in_fence
        fence.update(line)
        stripped = line.strip()
        if was_in_fence or fence.in_fence or (stripped.startswith("|") and stripped.endswith("|")):
            out.append(line)
            continue

        def _repl(m: re.Match) -> str:
            idx = resolve(m.group(1))
            return m.group(0) if idx is None else f"{m.group(0)} → [doc_idx {idx}]"

        out.append(_DOC_LINK_RE.sub(_repl, line))
    return "\n".join(out)


def _url_line(doc: dict, *, url: bool = True) -> list[str]:
    """``    URL: …`` and, with ``tags_key``, ``    tags: a, b`` under a
    result heading (each only when the page has one; the URL not when *url*
    is false: ``list_page_urls`` in the page listings)."""
    out = [f"    URL: {doc['url']}"] if doc["url"] and url else []
    if doc.get("tags"):
        out.append(f"    tags: {', '.join(doc['tags'])}")
    return out


# ---------------------------------------------------------------------------
# Subcommands
# ---------------------------------------------------------------------------

def cmd_sources(args):
    sources = load_sources(args.sources_file, explicit=args.sources_file_explicit)
    user_state = "" if os.path.exists(args.sources_file) else " — not present, presets only"
    print(f"Configured sources (presets: {PRESETS_FILE}; user file: {args.sources_file}{user_state})")
    print("=" * 60)
    for name, p in sorted(sources.items()):
        origin = "preset" if p["origin"] == PRESETS_FILE else "user"
        if p.get("members"):
            missing = _missing_members(sources, p)
            state = f"broken: {', '.join(missing)}" if missing else "search only"
            print(f"{name}  [{origin}, members, {state}]  {' + '.join(p['members'])}")
        else:
            print(f"{name}  [{origin}, {p['split']}]  {p['url'] or p['index_url']}")
        if p["description"]:
            print(f"    {p['description']}")
    print()
    print(f"({len(sources)} sources)")


def _header_source(profile: dict, path: str) -> str:
    """``source: <name>, file: <path>`` for the result headers, led by the
    profile's ``label`` when it has one."""
    lead = f"{profile['label']}, " if profile.get("label") else ""
    return f"{lead}source: {profile['name']}, file: {path}"


def _warn_if_untitled_ratio_high(profile: dict, docs: list[dict], path: str) -> None:
    """With ``untitled_warn_ratio`` set, warn on stderr when more than that
    share of the pages has no ``title:`` in its frontmatter (a title taken
    from the first body heading does not count). Only the commands that
    browse the whole corpus call this (fetch-index / search-index / search)."""
    limit = profile.get("untitled_warn_ratio")
    if limit is None or not docs:
        return
    untitled = sum(1 for d in docs if not d.get("fm_titled"))
    ratio = untitled / len(docs)
    if ratio > limit:
        print(
            f"WARNING: {untitled}/{len(docs)} documents ({ratio:.0%}) have no "
            f"title in {path}. The upstream format may have changed, or a "
            f"stray '{profile['frontmatter_delimiter']}' line inside a document body is being mistaken for "
            f"a new document boundary.",
            file=sys.stderr,
        )


def _print_packed(entries: list[str], width: int = 80) -> None:
    """Several entries per line, two spaces apart, while the line stays
    within *width* (a single longer entry gets a line of its own)."""
    line_buf = ""
    for entry in entries:
        if line_buf and len(line_buf) + len(entry) + 2 > width:
            print(line_buf)
            line_buf = entry
        else:
            line_buf = f"{line_buf}  {entry}" if line_buf else entry
    if line_buf:
        print(line_buf)


def cmd_fetch_index(args):
    profile = _get_profile(args)
    if profile["rank_from"] == "index":
        _fetch_index_from_index(args, profile)
        return
    profile, path, docs = _load_docs(args, profile)
    _warn_if_untitled_ratio_high(profile, docs, path)
    print(f"{profile.get('label') or profile['name']} llms-full.txt Document Index (file: {path})")
    print("=" * 60)
    print()
    offset, end, limit, paged = _page_window(args, profile, len(docs))
    titles = [f"[{i}] {d['title'] or '(untitled)'}" for i, d in enumerate(docs)][offset:end]
    if args.compact and profile.get("compact_pack"):
        _print_packed(titles)
    elif args.compact:
        for title in titles:
            print(title)
    else:
        for title, d in zip(titles, docs[offset:end]):
            print_entry(title, description=d["description"],
                        extra_lines=_url_line(d, url=profile["list_page_urls"]))
    print()
    if paged:
        _print_page_footer(offset, end, limit, len(docs), "documents")
    else:
        print(f"({len(docs)} documents total)")
    print()
    # a placeholder the reader replaces, maybe with a ref that starts with
    # "-": the ref goes after "--", the options before it
    next_hint("sections", *(_source_hint_args(args) + corpus_hint_args(args)), "--", "<page_ref>")


def _page_ref_retry(args):
    """``idx -> command`` re-running this invocation on page *idx*."""
    return retry_for_page_ref(args, _source_hint_args(args) + corpus_hint_args(args))


def _page_view(args) -> PageView:
    return _page_view_with_docs(args)[2]


def _page_view_with_docs(args) -> tuple[dict, list[dict], PageView]:
    profile = _get_profile(args)
    if _fetches_pages(profile):
        return _fetch_page_view(args, profile)
    profile, path, docs = _load_docs(args, profile)
    idx = _resolve_ref(profile, docs, args)
    d = docs[idx]
    header = [f"  URL: {d['url']}"] if d["url"] else []
    header.append(f"  (file: {path})")
    return profile, docs, PageView(
        idx=idx,
        title=d["title"] or "(untitled)",
        body_lines=d["body_lines"],
        header_lines=header,
        min_level=d["min_level"],
        # None keeps extract_content's default (a cut never ends mid-table)
        protect_tables=None if profile.get("protect_tables", True) else False,
        meta={"source": d["url"] or None, "tags": d.get("tags") or None},
    )


def cmd_sections(args):
    render_sections(_page_view(args), hint_args=_source_hint_args(args) + corpus_hint_args(args))


def cmd_content(args):
    profile, docs, page = _page_view_with_docs(args)
    transform = None
    if profile["link_annotations"] and not args.no_link_annotations:
        resolve = _link_resolver(profile, docs, page.idx)

        def transform(content: str) -> str:
            return annotate_doc_links(content, resolve)

    render_content(page, args, script=SCRIPT,
                   hint_args=_source_hint_args(args) + corpus_hint_args(args),
                   transform=transform)


def _ranked(args, profile: dict, docs: list[dict], limit: int, *, heading_rows=None):
    """Rank *docs* on title / description / tags / headings, and return each
    page's headings for ``--show-sections``. H1 / H2 are ``headings``; H3
    (``index_heading_level`` 3) are ``headings_extra``, which add the
    per-keyword +1 but never complete the all-keyword bonus (``score_entry``):
    a reference page names dozens of entries in H3, and letting them complete
    the bonus pushed out the page whose title is one of the words exactly.
    *heading_rows* are the pages' ``_heading_rows`` when the caller read them
    already, at least as deep as the profile's ``index_heading_level`` (the
    deeper ones are left out).

    Returns ``(scored, headings, h3_only, full_match)`` for
    ``_demote_h3_only``: *h3_only* = the ranked pages that only an H3 made
    candidates (without the H3 they score 0); *full_match* = the ranked
    pages whose title / description / tags / H1-H2 match every keyword."""
    entries = [{"title": d["title"] or "", "description": d["description"] or ""} for d in docs]
    depth = profile["index_heading_level"]
    rows = ([_heading_rows(d["body_lines"], depth) for d in docs] if heading_rows is None
            else [[(level, text) for level, text in r if level <= depth] for r in heading_rows])
    major = [[text for level, text in r if level <= 2] for r in rows]
    minor = [[text for level, text in r if level == 3] for r in rows]
    scored = search_index_entries(
        entries, args.query, limit=limit,
        get_extras=lambda _e, idx: {"tags": docs[idx].get("tags") or [], "headings": major[idx],
                                    "headings_extra": minor[idx]},
    )
    # the keywords score_entry scores (one made only of "-" / "_" is skipped there)
    keywords = [kw for kw in query_terms(args.query) if _norm(kw)]

    def major_score(idx, entry, kws):
        return score_entry(entry["title"], entry["description"], kws,
                           tags=docs[idx].get("tags") or [], headings=major[idx])

    h3_only = {idx for _score, idx, entry in scored if minor[idx] and major_score(idx, entry, keywords) == 0}
    full_match = {idx for _score, idx, entry in scored
                  if keywords and all(major_score(idx, entry, [kw]) > 0 for kw in keywords)}
    return scored, [[text for _level, text in r] for r in rows], h3_only, full_match


def _demote_h3_only(results: list[dict], h3_only: set, full_match: set, *,
                    include_changelog_priority: bool = False) -> list[dict]:
    """``search`` order for ``index_heading_level`` 3: a candidate that only
    an H3 brought in (*h3_only*) never stands above a candidate whose title,
    description, tags or H1 / H2 matched every keyword (*full_match*). Each
    such row that is above the last of those moves to just below it, in its
    own order; the body-only rows and everything else keep the
    ``search_rank_key`` order. The ranking lets an H3 page in (an API
    reference found by a function name), but its body hits must not push out
    the page whose title names the query: Vitest's CLI page lists every
    config option as an H3 and has more hits than the option's own page.
    A candidate that matched only some of the keywords is not such a page,
    and an H3-only page may stay above it (the H3 can name the query
    exactly: ``GitHub Workflow`` against a page whose description says
    "workflow").

    A Changelog / Release notes page (``is_low_priority``) is not an anchor
    unless *include_changelog_priority*: search_rank_key puts it last, and
    moving an ordinary page below it would undo that order. Nor is a page with
    no body hits: search_rank_key puts it below every page with hits, and the
    H3 page with hits (``citations``: Generating Text, against MCP pages whose
    description says the word) is the answer there."""
    def matched(r):
        return (not r["body_only"] and r["doc_idx"] in full_match and r["doc_idx"] not in h3_only
                and r["body_hits"]["total_matches"] > 0
                and (include_changelog_priority or not is_low_priority(r.get("title", ""))))
    last = max((i for i, r in enumerate(results) if matched(r)), default=-1)
    moved = [i for i in range(last) if not results[i]["body_only"] and results[i]["doc_idx"] in h3_only]
    if not moved:
        return results
    kept = [results[i] for i in range(last + 1) if i not in moved]
    return kept + [results[i] for i in moved] + results[last + 1:]


def _place_below_hits(results: list[dict], extras: list[dict], *,
                      include_changelog_priority: bool = False) -> list[dict]:
    """*results* with *extras* (``h3_only_keeps_full_search`` /
    ``h3_keeps_h2_results``) under the rows with body hits and above the rows
    with none, so that the order of *results* and its first row do not change.
    A Changelog / Release notes page stays last unless
    *include_changelog_priority*, as ``search_rank_key`` has it."""
    def low(r):
        return not include_changelog_priority and is_low_priority(r.get("title", ""))
    at = next((i for i, r in enumerate(results) if low(r) or r["body_hits"]["total_matches"] == 0), len(results))
    return (results[:at] + [r for r in extras if not low(r)] + results[at:]
            + [r for r in extras if low(r)])


def cmd_search_index(args):
    profile = _get_profile(args)
    if profile["rank_from"] == "index":
        _search_index_from_index(args, profile)
        return
    profile, path, docs = _load_docs(args, profile)
    _warn_if_untitled_ratio_high(profile, docs, path)
    if not args.query.strip():
        die("query must not be empty")
    scored, headings, _h3_only, _full_match = _ranked(args, profile, docs, args.limit)
    print(f'Search-index results for "{args.query}" ({_header_source(profile, path)})')
    print("=" * 60)
    print()
    if not scored:
        print("No matching documents found.")
        print()
        print("Tip: try broader keywords, 'search' for an automatic full-text fallback, "
              "or 'search-content' to search bodies directly")
    for score, idx, _entry in scored:
        d = docs[idx]
        extra = _url_line(d, url=profile["list_page_urls"])
        if args.show_sections:
            extra += [f"      - {h}" for h in headings[idx]]
        print_entry(f"[{idx}] {d['title'] or '(untitled)'} (score: {score})",
                    description=d["description"], extra_lines=extra)
    print(f"({len(scored)} results, {len(docs)} documents searched)")
    print()
    # a placeholder the reader replaces, maybe with a word that starts with
    # "-": the query goes after "--"
    next_hint("search", *(_source_hint_args(args) + corpus_hint_args(args)), "--", '"<query>"')


def _body_hits(args, d: dict):
    # a search limited to one page is where a long section's Next: line leads
    one_page = getattr(args, "page_ref", None) is not None
    return search_content_in_body(
        d["body_lines"], args.query, context_lines=args.context,
        max_matches_per_doc=args.max_hits, min_level=d["min_level"] or 2,
        max_snippet_chars=args.max_snippet_chars, page_title=d["title"] or "",
        long_section_hits=LONG_SECTION_HITS if one_page else MAX_SNIPPET_HITS,
    )


def cmd_search_content(args):
    profile = _get_profile(args)
    if _fetches_pages(profile):
        _search_content_fetch(args, profile)
        return
    profile, path, docs = _load_docs(args, profile)
    if not args.query.strip():
        die("query must not be empty")
    targets = ([_resolve_ref(profile, docs, args)]
               if args.page_ref is not None else range(len(docs)))
    print(f'Search-content results for "{args.query}" ({_header_source(profile, path)})')
    print("=" * 60)
    print()
    total = 0
    collected = []
    for idx in targets:
        hits = _body_hits(args, docs[idx])
        if hits["total_matches"] == 0:
            continue
        total += hits["total_matches"]
        collected.append((idx, hits))
    # Changelog pages last, then strict-AND before "[partial match]", then
    # most hits, then doc order; --limit cuts only after ordering (same key in
    # every script).
    collected.sort(key=lambda t: search_content_rank_key(
        t[0], docs[t[0]]["title"], t[1],
        include_changelog_priority=args.include_changelog_priority))
    matched = len(collected)
    printed = 0
    shown = []
    for idx, hits in collected[: max(args.limit, 0)]:
        d = docs[idx]
        printed += 1
        shown.append((idx, hits, ()))
        print_page_hits(f"[{idx}] {d['title'] or '(untitled)'}", hits, noun="document", extra_lines=_url_line(d),
                        anchor_for=_anchor_for(profile, d), show_overflow=profile["show_overflow"])
    if total == 0:
        print("No matching content found.")
        print()
        if _no_index_hint(args, profile):
            print("Tip: try broader keywords (search-index also needs --index-file with --file)")
        else:
            print("Tip: try broader keywords or 'search-index' to find relevant documents first")
        print()
        render_zero_hits(args.query, (d["body_lines"] for d in docs),
                         subcommand="search-content",
                         hint_args=_source_hint_args(args) + corpus_hint_args(args),
                         index_hint_args=(None if _no_index_hint(args, profile)
                                          else _source_hint_args(args) + corpus_hint_args(args)),
                         scope="documents", restricted_to=args.page_ref)
        return
    print(f"({total} hits across {matched} documents, showing top {printed})")
    print()
    render_next_content(hit_candidates(shown),
                        hint_args=_source_hint_args(args) + corpus_hint_args(args),
                        query=args.query, one_page=args.page_ref is not None)


def _search_results(args, profile: dict) -> tuple:
    """Rank and drill one source for ``search``: ``(profile, path, docs,
    results, from_index, skipped)`` with *results* in display order and
    *skipped* the number of candidate pages that could not be fetched
    (``body: "fetch"``). *profile* is the one the split chose (``split: "auto"``)."""
    if _fetches_pages(profile):
        return _fetch_search_results(args, profile)
    profile, path, docs = _load_docs(args, profile)
    _warn_if_untitled_ratio_high(profile, docs, path)
    if not args.query.strip():
        die("query must not be empty")
    if not profile["h3_keeps_h2_results"]:
        return profile, path, docs, _search_rows(args, profile, docs), profile["rank_from"] == "index", 0
    # Both indexes rank on the same headings, read once (reading every page's
    # headings is most of a ranking's time): the H1 / H2 index takes the
    # H1 / H2 of them. The key needs rank_from "pages", so from_index is false.
    rows = [_heading_rows(d["body_lines"], profile["index_heading_level"]) for d in docs]
    results = _search_rows(args, profile, docs, _ranked(args, profile, docs, args.top_n, heading_rows=rows))
    return profile, path, docs, _with_h2_rows(args, profile, docs, results, rows), False, 0


def _search_rows(args, profile: dict, docs: list[dict], ranked=None) -> list[dict]:
    """The ``search`` rows of *docs* in display order: the candidates drilled
    into their bodies, the rows of the full-corpus search, ordered.
    *ranked* is ``_ranked``'s result when the caller has it already."""
    h3_only, full_match = set(), set()
    if profile["rank_from"] == "index":
        # ranked on the llms.txt entries (their titles and URLs are shown)
        results = _index_candidates(args, profile, docs)
    else:
        scored, _headings_unused, h3_only, full_match = ranked or _ranked(args, profile, docs, args.top_n)
        results = [
            {"doc_idx": idx, "index_score": score, "body_hits": _body_hits(args, docs[idx]), "body_only": False,
             "title": docs[idx]["title"] or "(untitled)", "url": None}
            for score, idx, _entry in scored
        ]
    # The full-corpus search also runs when the candidates have body hits but
    # none has every keyword in one section (full_corpus_extra_hits).
    # It takes one min_level for the whole corpus; every page of a profile
    # shares its split, so the first page's is used.
    level = (docs[0]["min_level"] or 2) if docs else 2

    def extra_rows(rows, skip=()):
        return [{"doc_idx": idx, "index_score": None, "body_hits": hits, "body_only": True,
                 "title": docs[idx]["title"] or "(untitled)", "url": None}
                for idx, hits in full_corpus_extra_hits(
                    rows, [d["body_lines"] for d in docs], args.query, context_lines=args.context,
                    max_matches_per_doc=args.max_hits, max_snippet_chars=args.max_snippet_chars,
                    min_level=level, limit=args.top_n,
                    include_changelog_priority=args.include_changelog_priority,
                    titles=[d["title"] or "" for d in docs],
                ) if idx not in skip]

    usual = extra_rows(results)
    below = []
    if profile["h3_only_keeps_full_search"] and h3_only:
        # what the full-corpus search adds when the H3-only candidates are not
        # counted: their body hits must not stop it, but they keep their place
        below = extra_rows([r for r in results if r["doc_idx"] not in h3_only],
                           skip={r["doc_idx"] for r in results + usual})
    results += usual
    results.sort(key=lambda r: search_rank_key(r, include_changelog_priority=args.include_changelog_priority))
    # empty unless the profile's index reads H3: the order is then search_rank_key's
    results = _demote_h3_only(results, h3_only, full_match,
                              include_changelog_priority=args.include_changelog_priority)
    return _place_below_hits(results, below, include_changelog_priority=args.include_changelog_priority)


def _with_h2_rows(args, profile: dict, docs: list[dict], results: list[dict], heading_rows: list) -> list[dict]:
    """``h3_keeps_h2_results``: *results* (the rows of the index that reads
    H3) and, under its rows with body hits, the rows with body hits that the
    H1 / H2 index (``index_heading_level`` 2) shows and *results* does not, in
    that index's order, as that index shows them (its ``index_score``, its
    ``[body-only]``). An H3's +1 can take a candidate slot from a page that
    the H1 / H2 index ranks (same score or one point above, then document
    order), and a candidate it brings in can stop the full-corpus search with
    its body hits: either way a page with body hits left the list. The rows,
    order and first row of *results* stay. When the H1 / H2 candidates are the
    pages of *results*' candidates, that index shows nothing more and is not
    searched. A row put back carries ``h2_row``. *heading_rows* are the
    pages' headings as the index that reads H3 ranked on them."""
    h2 = dict(profile, index_heading_level=2, h3_only_keeps_full_search=False, h3_keeps_h2_results=False)
    ranked = _ranked(args, h2, docs, args.top_n, heading_rows=heading_rows)
    if {idx for _score, idx, _entry in ranked[0]} == {r["doc_idx"] for r in results if not r["body_only"]}:
        return results
    listed = {r["doc_idx"] for r in results}
    back = [dict(r, h2_row=True) for r in _search_rows(args, h2, docs, ranked)
            if r["body_hits"]["total_matches"] > 0 and r["doc_idx"] not in listed]
    return _place_below_hits(results, back, include_changelog_priority=args.include_changelog_priority)


def _h2_rows_note(results: list[dict]) -> str:
    """What the header adds when ``_with_h2_rows`` put rows back."""
    back = sum(1 for r in results if r.get("h2_row"))
    return f"; {back} more from the H1/H2 index after the rows with hits" if back else ""


def _print_body_only_notice(profile: dict, results: list[dict]) -> None:
    # no results at all (body "fetch": every candidate failed to fetch) is
    # not a list of body-only results
    if results and all(r["body_only"] for r in results):
        ranked_on = "title/description/tags" if profile.get("tags_key") else "title/description"
        print(f"  (no {ranked_on} match — showing full-body search results instead)")
        print()


def _print_search_rows(profile: dict, docs: list[dict], results: list[dict], prefix: str = "") -> None:
    """The result blocks of one source; *prefix* (``[<source>] ``) leads each
    title line when several sources are listed together."""
    for r in results:
        tag = " [body-only]" if r["body_only"] else f" (index_score: {r['index_score']})"
        # an index row shows the entry's URL (as llms.txt writes it); the
        # anchor is made from it the same way as from a page's URL
        shown = {"url": r["url"]} if r["url"] else docs[r["doc_idx"]]
        print_search_result(f"{prefix}[{r['doc_idx']}] {r['title']}{tag}", r["body_hits"],
                            extra_lines=_url_line(shown),
                            anchor_for=_anchor_for(profile, shown),
                            show_overflow=profile["show_overflow"])


def cmd_search(args):
    profile = _get_profile(args, members_ok=True)
    if profile.get("members"):
        _search_members(args, profile)
        return
    profile, path, docs, results, from_index, skipped = _search_results(args, profile)
    fetch = _fetches_pages(profile)
    print(f'Search results for "{args.query}" ({_header_source(profile, path)})')
    if from_index:
        print(f"  (index: {args.index_file or _index_cache_path(args.cache_dir, profile)})")
    else:
        print(f"  (top-{args.top_n} candidate docs drilled into bodies{_h2_rows_note(results)})")
    if fetch:
        print(f"  (top-{args.top_n} candidate pages fetched on demand)")
    print("=" * 60)
    print()
    if not results and not skipped:
        print("No matching documents found.")
        print()
        print(_fetch_zero_tip(args, profile) if fetch
              else "Tip: try broader keywords or 'search-content' for a full-body scan")
        print()
        texts, scope = _zero_hit_texts(profile, docs)
        render_zero_hits(args.query, texts,
                         subcommand="search",
                         hint_args=_source_hint_args(args) + corpus_hint_args(args),
                         index_hint_args=(None if _no_index_hint(args, profile)
                                          else _source_hint_args(args) + corpus_hint_args(args)),
                         scope=scope)
        return
    _print_body_only_notice(profile, results)
    _print_search_rows(profile, docs, results)
    if fetch:
        print(f"({len(results)} documents, ranked via index → body fetch)")
    elif from_index:
        print(f"({len(results)} documents from {_label(profile)})")
    else:
        print(f"({len(results)} documents, ranked via index → body)")
    _skipped_line(skipped)
    print()
    # The top index candidate keeps a Next: line even when appended pages
    # rank above it (a row put back from the H1 / H2 index is not it).
    keep = next(((r["doc_idx"], ()) for r in results if not r["body_only"] and not r.get("h2_row")), None)
    render_next_content(hit_candidates([(r["doc_idx"], r["body_hits"], ()) for r in results],
                                       keep=keep),
                        hint_args=_source_hint_args(args) + corpus_hint_args(args),
                        query=args.query)


def _search_members(args, alias: dict) -> None:
    """``search`` on a ``members`` alias: each member in the listed order, as
    ``search --source <member>`` would rank it, under a ``--- <label>
    (--source <member>) ---`` heading, each title line led by ``[<member>]``.
    Page numbers are per source, so every ``Next:`` line carries its page's
    own ``--source``. Every member is searched before anything is printed: a
    member that cannot be read (no cache and no network, a join rate below
    the guard) stops the whole search with its own error, rather than
    printing the others as if they were all."""
    names = alias["members"]
    if not args.query.strip():
        die("query must not be empty")
    for opt, value in (("--file", args.file), ("--index-file", args.index_file)):
        if value is not None:
            die(f"{opt} is a file of one source, and --source {args.source} names several "
                f"({', '.join(names)}): search one of them with {opt} (--source <name>)", code=2)
    args.members = names
    runs = [(member["name"], *_search_results(args, member)) for member in alias["member_profiles"]]
    labels = " + ".join(_label(run[1]) for run in runs)
    print(f'Search results for "{args.query}" ({labels}; source: {args.source})')
    print("=" * 60)
    print()
    ranked = []
    # The top index candidate (of the first member that has one) keeps a
    # Next: line even when appended pages rank above it (a row put back from
    # the H1 / H2 index is not it).
    keep = None
    for name, profile, _path, _docs, results, _from_index, skipped in runs:
        extra = ("--source", shlex.quote(name))
        ranked += [(r["doc_idx"], r["body_hits"], extra) for r in results]
        if keep is None:
            keep = next(((r["doc_idx"], extra) for r in results
                         if not r["body_only"] and not r.get("h2_row")), None)
        print(f"--- {_label(profile)} (--source {name}) ---")
        print()
        if not results:
            print(f"  (no matching documents in {_label(profile)})")
            _skipped_line(skipped)
            print()
            continue
        _print_body_only_notice(profile, results)
        _print_search_rows(profile, _docs, results, prefix=f"[{name}] ")
        print(f"({len(results)} documents from {_label(profile)}{_h2_rows_note(results)})")
        _skipped_line(skipped)
        print()
    if not ranked:
        print("No matching documents found.")
        print()
        print("Tip: try broader keywords, another --source, or 'search-content' for a full-body scan")
        for name, profile, _path, docs, _results, _from_index, _skipped in runs:
            print()
            print(f"--- {_label(profile)} (--source {name}) ---")
            texts, scope = _zero_hit_texts(profile, docs)
            render_zero_hits(args.query, texts,
                             subcommand="search",
                             hint_args=_source_hint_args(args, name) + corpus_hint_args(args),
                             index_hint_args=(None if _no_index_hint(args, profile)
                                              else _source_hint_args(args, name) + corpus_hint_args(args)),
                             scope=scope)
        return
    print(f"Note: page numbers are per source. For follow-up commands, pass the --source "
          f"<{'|'.join(names)}> shown in brackets.")
    print()
    render_next_content(hit_candidates(ranked, keep=keep),
                        hint_args=_source_hint_args(args) + corpus_hint_args(args),
                        query=args.query)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def _add_common(parser, *, source: bool = True) -> None:
    parser.add_argument(
        "--sources-file", default=None,
        help=f"User profiles file, overlaid on the bundled presets "
             f"(default: ${SOURCES_ENV} or ~/.config/llms-docs/sources.json; may be absent)",
    )
    if not source:
        return
    parser.add_argument("--source", required=True,
                        help="Profile name (a bundled preset or one in the sources file; see `sources`)")
    parser.add_argument("--file", default=None,
                        help="Read a local llms-full.txt instead of fetching the profile's url")
    parser.add_argument("--index-file", default=None,
                        help="Read a local llms.txt for the profile's index_url (page URLs by title)")
    add_cache_dir_arg(parser)
    add_max_age_arg(parser)


def _nonneg_int(text: str) -> int:
    """argparse ``type`` of an integer option that must be 0 or more (a
    negative ``--top-n`` would slice all but the last candidates)."""
    try:
        value = int(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"invalid int value: {text!r}") from None
    if value < 0:
        raise argparse.ArgumentTypeError(f"must be 0 or more, got {value}")
    return value


def build_parser() -> argparse.ArgumentParser:
    """The command-line parser of ``main()``. Building it reads this module's
    ``cmd_*`` functions, ``_common``'s ``DEFAULT_*`` values,
    ``default_cache_dir()`` (the ``--cache-dir`` default), the ``prog`` (from
    ``sys.argv[0]``, or from 3.14 how Python was started) and, from 3.14,
    whether argparse colors."""
    parser = argparse.ArgumentParser(description="Progressive loader for any llms-full.txt described in sources.json")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("sources", help="List configured source profiles")
    _add_common(p, source=False)
    p.set_defaults(func=cmd_sources)

    p = sub.add_parser("fetch-index", help="Fetch and print the document index")
    _add_common(p)
    p.add_argument("--compact", action="store_true", help="One title per line")
    p.add_argument("--offset", type=int, default=0, help="Skip the first N entries (default: 0)")
    p.add_argument("--limit", type=int, default=None,
                   help="Max entries to show (default: the profile's index_page_size, else all; 0 = all)")
    p.set_defaults(func=cmd_fetch_index)

    p = sub.add_parser("search-index", help="Rank documents by keyword (title/description/headings)")
    p.add_argument("query", help="Space-separated keywords (AND search)")
    _add_common(p)
    p.add_argument("--limit", type=int, default=15, help="Max results (default: 15)")
    p.add_argument("--show-sections", action="store_true", help="Show the headings the index reads for each result "
                        "(H1-H3; H1/H2 with the profile's index_heading_level 2)")
    p.set_defaults(func=cmd_search_index)

    p = sub.add_parser("search-content", help="Keyword search across document bodies")
    p.add_argument("query", help="Space-separated keywords (AND search)")
    p.add_argument("--page-ref", default=None, help="Restrict to one document")
    _add_common(p)
    p.add_argument("--limit", type=int, default=10, help="Max documents to display (default: 10)")
    p.add_argument("--context", type=int, default=2, help="Context lines around each hit (default: 2)")
    p.add_argument("--max-hits", type=int, default=5, help="Max hits per document (default: 5)")
    add_max_snippet_chars_arg(p)
    add_include_changelog_priority_arg(p)
    p.set_defaults(func=cmd_search_content)

    p = sub.add_parser("sections", help="List sections in a document")
    p.add_argument("page_ref", help=_PAGE_REF_HELP)
    _add_common(p)
    p.set_defaults(func=cmd_sections)

    p = sub.add_parser("content", help="Print document/section content")
    p.add_argument("page_ref", help=_PAGE_REF_HELP)
    add_heading_path_arg(p)
    _add_common(p)
    add_max_chars_arg(p)
    p.add_argument("--no-subsection-hints", action="store_true",
                   help="Suppress the subsection hint block printed before/after content")
    p.add_argument("--no-link-annotations", action="store_true",
                   help="Suppress the '→ [doc_idx N]' annotations a profile with "
                        "link_annotations adds after in-body links to its pages")
    p.set_defaults(func=cmd_content)

    p = sub.add_parser("search", help="Smart search: rank documents and drill into the top N bodies")
    p.add_argument("query", help="Space-separated keywords (AND search)")
    _add_common(p)
    p.add_argument("--top-n", type=_nonneg_int, default=5,
                   help="Candidate documents to drill into (default: 5)")
    p.add_argument("--max-hits", type=int, default=3, help="Max body hits per document (default: 3)")
    p.add_argument("--context", type=int, default=2, help="Context lines around each hit (default: 2)")
    add_max_snippet_chars_arg(p)
    add_include_changelog_priority_arg(p)
    p.set_defaults(func=cmd_search)
    return parser


def main():
    args = build_parser().parse_args()
    resolve_sources_file(args)
    args.func(args)


if __name__ == "__main__":
    main()
