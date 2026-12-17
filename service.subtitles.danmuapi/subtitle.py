# -*- coding: utf-8 -*-
"""Subtitle module entry: manual danmu search from Kodi's subtitle dialog.

Kodi calls this with ?action=search|manualsearch|download. Search lists
episodes from the configured danmu_api; download fetches the comments,
converts them to ASS and hands the file back to Kodi as the subtitle.
"""

import os
import sys
import urllib.parse

import xbmc
import xbmcaddon
import xbmcgui
import xbmcplugin

ADDON = xbmcaddon.Addon()
sys.path.append(os.path.join(ADDON.getAddonInfo("path"), "resources", "lib"))

import kodiutil  # noqa: E402
from api import DanmuApiError  # noqa: E402

HANDLE = int(sys.argv[1])


def _playing_info(search_string=None):
    filename = ""
    try:
        playing = xbmc.Player().getPlayingFile()
        filename = os.path.splitext(os.path.basename(playing))[0]
    except Exception:
        pass
    season = xbmc.getInfoLabel("VideoPlayer.Season")
    episode = xbmc.getInfoLabel("VideoPlayer.Episode")
    return {
        "tvshow": xbmc.getInfoLabel("VideoPlayer.TVShowTitle"),
        "title": search_string or xbmc.getInfoLabel("VideoPlayer.OriginalTitle")
                 or xbmc.getInfoLabel("VideoPlayer.Title"),
        "originaltitle": xbmc.getInfoLabel("VideoPlayer.OriginalTitle"),
        "season": season,
        "episode": episode,
        "filename": filename,
    }


def search(params):
    if not kodiutil.get_setting("api_url"):
        xbmcgui.Dialog().notification(
            ADDON.getAddonInfo("name"),
            ADDON.getLocalizedString(32013),
            xbmcgui.NOTIFICATION_WARNING, 5000)
        xbmcplugin.endOfDirectory(HANDLE)
        return
    manual = params.get("action") == "manualsearch"
    info = _playing_info(params.get("searchstring") if manual else None)
    api = kodiutil.make_api()
    results = []
    # 1) Exact episode search by show/title name.
    names = []
    for key in ("tvshow", "title", "filename"):
        value = (info.get(key) or "").strip()
        if value and value not in names:
            names.append(value)
    episode_no = info.get("episode") if str(info.get("episode") or "").isdigit() else None
    for name in names:
        try:
            found = api.search_episodes(name, episode_no)
        except DanmuApiError as exc:
            kodiutil.log("search_episodes failed: %s" % exc)
            found = []
        if found:
            results = found
            break
    # 2) Fall back to auto match (single best episode).
    if not results:
        match = kodiutil.auto_match(info)
        if match:
            results = [{
                "episodeId": match.get("episodeId"),
                "episodeTitle": match.get("episodeTitle") or "",
                "animeId": match.get("animeId"),
                "animeTitle": match.get("animeTitle") or "",
                "typeDescription": match.get("typeDescription") or "",
            }]
    for item in results:
        label = item["animeTitle"]
        label2 = item["episodeTitle"]
        if item.get("typeDescription"):
            label2 = "%s (%s)" % (label2, item["typeDescription"])
        listitem = xbmcgui.ListItem(label=label, label2=label2)
        listitem.setProperty("language", "zh")
        listitem.setProperty("sync", "true")
        listitem.setProperty("hearing_imp", "false")
        url = "plugin://%s/?action=download&filename=danmu_%s.ass" % (
            ADDON.getAddonInfo("id"), item["episodeId"])
        xbmcplugin.addDirectoryItem(handle=HANDLE, url=url,
                                    listitem=listitem, isFolder=False)
    xbmcplugin.endOfDirectory(HANDLE)


def download(params):
    filename = params.get("filename") or ""
    episode_id = filename.replace("danmu_", "").replace(".ass", "")
    try:
        path, count = kodiutil.build_ass_for_episode(episode_id)
        kodiutil.log("downloaded %d danmu -> %s" % (count, path))
    except DanmuApiError as exc:
        kodiutil.log("download failed: %s" % exc)
        xbmcgui.Dialog().notification(
            ADDON.getAddonInfo("name"),
            ADDON.getLocalizedString(32012),
            xbmcgui.NOTIFICATION_ERROR, 5000)
        xbmcplugin.endOfDirectory(HANDLE)
        return
    listitem = xbmcgui.ListItem(path=path)
    xbmcplugin.addDirectoryItem(handle=HANDLE, url=path,
                                listitem=listitem, isFolder=False)
    xbmcplugin.endOfDirectory(HANDLE)


def main():
    params = dict(urllib.parse.parse_qsl(sys.argv[2].lstrip("?")))
    action = params.get("action")
    if action in ("search", "manualsearch"):
        search(params)
    elif action == "download":
        download(params)


if __name__ == "__main__":
    main()
