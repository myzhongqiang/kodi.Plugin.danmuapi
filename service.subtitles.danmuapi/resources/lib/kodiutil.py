# -*- coding: utf-8 -*-
"""Kodi-side helpers shared by the auto service and the subtitle module."""

import hashlib
import os
import sys

import xbmc
import xbmcaddon
import xbmcvfs

ADDON = xbmcaddon.Addon()
ADDON_ID = ADDON.getAddonInfo("id")

sys.path.append(os.path.join(ADDON.getAddonInfo("path"), "resources", "lib"))

from api import DanmuApi, DanmuApiError  # noqa: E402
from ass import comments_to_ass  # noqa: E402


def log(msg):
    xbmc.log("[%s] %s" % (ADDON_ID, msg), xbmc.LOGINFO)


def get_setting(key, default=""):
    try:
        value = ADDON.getSetting(key)
    except Exception:
        value = None
    return value if value not in (None, "") else default


def get_bool(key, default=False):
    value = get_setting(key, "")
    if value == "":
        return default
    return value.lower() == "true"


def get_int(key, default=0):
    try:
        return int(float(get_setting(key, str(default))))
    except (TypeError, ValueError):
        return default


def get_float(key, default=0.0):
    try:
        return float(get_setting(key, str(default)))
    except (TypeError, ValueError):
        return default


def make_api():
    return DanmuApi(get_setting("api_url"), log=log)


def cache_dir():
    path = xbmcvfs.translatePath(
        "special://profile/addon_data/%s/cache" % ADDON_ID)
    if not xbmcvfs.exists(path):
        xbmcvfs.mkdirs(path)
    return path


def _apply_opacity_to_ass(ass_text, opacity_percent):
    """Rewrite style colour alphas in a server-provided ASS text.

    ASS alpha is inverted (00 = opaque). All four colour fields of
    Style lines are touched: if the outline colour kept its opaque
    alpha, the solid border would keep the danmu looking bold no
    matter how far the fill fades (the v0.2.6 "50% looks the same"
    bug).
    """
    opacity = max(10, min(100, int(opacity_percent)))
    if opacity >= 100:
        return ass_text
    alpha = "%02X" % int(round((100 - opacity) * 255 / 100.0))
    out = []
    for line in ass_text.splitlines():
        if line.startswith("Style:"):
            fields = line.split(",")
            for idx in (3, 4, 5, 6):  # Primary, Secondary, Outline, Back
                if idx < len(fields):
                    fields[idx] = re.sub(
                        r"&H[0-9A-Fa-f]{2}", "&H" + alpha, fields[idx].strip(), count=1)
            line = ",".join(fields)
        out.append(line)
    return "\n".join(out) + "\n"


def build_ass_for_episode(episode_id):
    """Fetch comments for episode_id and write an ASS file.

    Returns (path, danmu_count). Raises DanmuApiError on failure.
    """
    api = make_api()
    result = api.get_comments(episode_id)
    # Include the display settings in the cache key so changing font
    # size / opacity / etc. regenerates the ASS instead of reusing a
    # stale cached file.
    key_material = "|".join([
        get_setting("api_url"), str(episode_id),
        str(get_int("font_size", 52)), str(get_int("scroll_seconds", 12)),
        str(get_int("max_rows", 18)), str(get_int("area_percent", 100)),
        str(get_int("opacity_percent", 100)),
        str(get_float("offset_seconds", 0.0)),
    ])
    key = hashlib.md5(key_material.encode("utf-8")).hexdigest()
    path = os.path.join(cache_dir(), "danmu_%s.ass" % key)
    if isinstance(result, str):  # server answered ASS directly
        count = result.count("Dialogue:")
        result = _apply_opacity_to_ass(result, get_int("opacity_percent", 100))
        # utf-8-sig writes a BOM so Kodi detects UTF-8 instead of
        # falling back to a legacy Chinese charset (GBK), which turned
        # the danmu text into mojibake on TV boxes.
        with open(path, "w", encoding="utf-8-sig") as fh:
            fh.write(result.lstrip("\ufeff"))
        return path, count
    ass_text, count = comments_to_ass(
        result,
        font_size=get_int("font_size", 52),
        scroll_seconds=get_float("scroll_seconds", 12.0),
        static_seconds=5.0,
        max_rows=get_int("max_rows", 18),
        area_percent=get_int("area_percent", 100),
        offset_seconds=get_float("offset_seconds", 0.0),
        opacity_percent=get_int("opacity_percent", 100),
    )
    if count == 0:
        raise DanmuApiError("No danmu comments for episode %s" % episode_id)
    with open(path, "w", encoding="utf-8-sig") as fh:
        fh.write(ass_text.lstrip("\ufeff"))
    return path, count


import re

_CLEAN_PATTERNS = [
    re.compile(r"剧场版\s*\d+"),                    # 剧场版29
    re.compile(r"[-_ ]?(1080p|720p|2160p|4k|480p)", re.IGNORECASE),
    re.compile(r"[-_ ]?(bdrip|bluray|web-dl|hdtv|x264|x265|hevc)", re.IGNORECASE),
]


def _clean_variants(name):
    """Extra match candidates with decorations removed.

    Measured against danmu_api: "名侦探柯南剧场版29 高速公路的堕天使-1080p"
    matches nothing, while the cleaned "名侦探柯南 高速公路的堕天使"
    (and even the bare "高速公路的堕天使") match fine.
    """
    variants = []
    # Fansub release names pack every segment into brackets, e.g.
    # "[银色子弹字幕组][名侦探柯南][剧场版29 高速公路的堕天使][BDRIP][1080P]".
    # Offer each bracket segment (cleaned) on its own, plus the show
    # segment combined with the title segment.
    segments = re.findall(r"[\[【]([^\]】]+)[\]】]", name)
    if segments:
        # Bracket release name: only the segments are usable. Cleaning
        # the whole string just mangles the brackets, and segments like
        # "[简繁日多语MKV]" or "[PGS]" are release tags, not titles.
        junk = re.compile(r"字幕组|简繁|繁简|简日|繁日|双语|多语|内嵌|外挂|PGS")
        cleaned_segments = []
        for segment in segments:
            if junk.search(segment):
                continue
            seg = segment
            for pattern in _CLEAN_PATTERNS:
                seg = pattern.sub("", seg)
            seg = re.sub(r"\s{2,}", " ", seg).strip(" -_")
            if seg:
                cleaned_segments.append(seg)
                variants.append(seg)
        # Fansub order is [group][show][title]..., so only combine a
        # leading segment (group/show position) with a later one.
        # Iterate by the later segment first so the show+title pair
        # lands early in the list.
        for j in range(1, len(cleaned_segments)):
            for i in range(min(j, 2)):
                combo = "%s %s" % (cleaned_segments[i], cleaned_segments[j])
                if combo not in variants:
                    variants.append(combo)
        return variants
    cleaned = name
    for pattern in _CLEAN_PATTERNS:
        cleaned = pattern.sub("", cleaned)
    cleaned = re.sub(r"\s{2,}", " ", cleaned).strip(" -_")
    if cleaned and cleaned != name:
        variants.append(cleaned)
    # Bare title after a "名侦探柯南"-style show prefix / colon.
    for sep in ("：", ":"):
        if sep in cleaned:
            tail = cleaned.split(sep, 1)[1].strip()
            if tail and tail != cleaned:
                variants.append(tail)
    parts = cleaned.split(" ", 1)
    if len(parts) == 2 and len(parts[0]) >= 2 and parts[1]:
        if parts[1] not in variants:
            variants.append(parts[1])
    return variants


def candidate_file_names(info):
    """Build match fileName candidates from a dict of video info.

    info keys: tvshow, title, originaltitle, season, episode, filename
    (basename without path is fine; danmu_api parses SxxExx itself).
    """
    candidates = []
    show = (info.get("tvshow") or "").strip()
    title = (info.get("title") or "").strip()
    season = info.get("season")
    episode = info.get("episode")
    try:
        season = int(season)
    except (TypeError, ValueError):
        season = -1
    try:
        episode = int(episode)
    except (TypeError, ValueError):
        episode = -1
    if show and episode > 0:
        if season > 0:
            candidates.append("%s S%02dE%02d" % (show, season, episode))
        else:
            candidates.append("%s E%02d" % (show, episode))
    filename = (info.get("filename") or "").strip()
    if filename:
        candidates.append(filename)
    if show and title and title != show:
        candidates.append("%s %s" % (show, title))
    if title:
        candidates.append(title)
    original = (info.get("originaltitle") or "").strip()
    if original and original not in candidates:
        candidates.append(original)
    # Cleaned variants (decorations removed) as fallbacks. A raw
    # bracket release name itself is not a candidate: danmu_api cannot
    # parse it, and the call would just waste seconds.
    expanded = []
    for name in candidates:
        if "[" not in name and "【" not in name:
            expanded.append(name)
        for variant in _clean_variants(name):
            if variant not in expanded:
                expanded.append(variant)
    # De-duplicate, keep order. Cap the list: every candidate costs a
    # match request against danmu_api, and a miss can take seconds.
    seen = set()
    unique = []
    for name in expanded:
        if name and name not in seen:
            seen.add(name)
            unique.append(name)
    # Drop candidates that are just the show part of a longer one
    # (e.g. a bare "名侦探柯南" next to "名侦探柯南 高速公路的堕天使").
    # Verified live: /match on a bare show name happily returns the
    # show's EPISODE 1 -- a wrong, silent match is worse than none.
    # (The search fallback may still use the bare name safely: there
    # the episode/movie filter applies to the results.)
    unique = [name for name in unique
              if not any(other != name and other.startswith(name + " ")
                         for other in unique)]
    return unique[:10]


def auto_match(info):
    """Try the candidate names in order; return a match dict or None.

    If /match finds nothing, fall back to /search/episodes (the same
    path the manual subtitle search uses): for TV by episode number,
    for movies with episode="movie".
    """
    api = make_api()
    for name in candidate_file_names(info):
        try:
            match = api.match(name)
        except DanmuApiError as exc:
            log("match failed for %r: %s" % (name, exc))
            continue
        if match:
            log("matched %r -> episode %s (%s / %s)"
                % (name, match.get("episodeId"), match.get("animeTitle"),
                   match.get("episodeTitle")))
            return match
    # Fallback: episode search.
    results = episode_search_results(info)
    if results:
        first = results[0]
        log("search fallback -> episode %s (%s / %s)"
            % (first.get("episodeId"), first.get("animeTitle"),
               first.get("episodeTitle")))
        return first
    return None


def episode_search_results(info):
    """All /search/episodes hits for this video, across sources.

    For a TV episode this yields one entry per source that carries the
    episode; for a movie, the movie entries. Order is the server's.
    """
    api = make_api()
    episode = info.get("episode")
    try:
        episode = int(episode)
    except (TypeError, ValueError):
        episode = -1
    episode_arg = str(episode) if episode > 0 else "movie"
    names = []
    for key in ("tvshow", "title", "filename"):
        value = (info.get(key) or "").strip()
        if value and value not in names:
            names.append(value)
        for variant in _clean_variants(value):
            if variant not in names:
                names.append(variant)
    results = []
    seen = set()
    for name in names[:5]:
        try:
            hits = api.search_episodes(name, episode_arg)
        except DanmuApiError as exc:
            log("search failed for %r: %s" % (name, exc))
            continue
        for hit in hits:
            episode_id = hit.get("episodeId")
            if episode_id and episode_id not in seen:
                seen.add(episode_id)
                results.append(hit)
        if len(results) >= 8:
            break
    return results


def build_ass_with_fallback(info, first_match):
    """Build the ASS for first_match; if that episode turns out to
    have no comments (a source can list an episode yet serve zero
    danmu -- seen live with Conan, episode 10143), walk the other
    sources' entries for the same episode until one has comments.

    Returns (path, count). Raises DanmuApiError if every source fails.
    """
    tried = []
    last_exc = None
    episode_ids = []
    if first_match and first_match.get("episodeId"):
        episode_ids.append(first_match["episodeId"])
    for hit in episode_search_results(info):
        if hit.get("episodeId") not in episode_ids:
            episode_ids.append(hit["episodeId"])
    for episode_id in episode_ids[:6]:
        try:
            path, count = build_ass_for_episode(episode_id)
            if tried:
                log("episode %s worked after %s had no comments"
                    % (episode_id, tried))
            return path, count
        except DanmuApiError as exc:
            log("episode %s unusable: %s" % (episode_id, exc))
            tried.append(episode_id)
            last_exc = exc
    if last_exc:
        raise last_exc
    raise DanmuApiError("No danmu source found")
