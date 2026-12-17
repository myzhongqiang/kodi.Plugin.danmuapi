# -*- coding: utf-8 -*-
"""Background service: auto-load danmu when playback starts.

On AV start it reads the playing video's show/title/season/episode,
asks the configured danmu_api to match it, downloads the comments,
converts them to ASS and attaches the file as a subtitle track.
"""

import os
import sys

import xbmc
import xbmcaddon
import xbmcgui

ADDON = xbmcaddon.Addon()
sys.path.append(os.path.join(ADDON.getAddonInfo("path"), "resources", "lib"))

import kodiutil  # noqa: E402
from api import DanmuApiError  # noqa: E402


def notify(message_id, *fmt):
    try:
        text = ADDON.getLocalizedString(message_id) % fmt if fmt else \
            ADDON.getLocalizedString(message_id)
    except Exception:
        text = str(message_id)
    xbmcgui.Dialog().notification(
        ADDON.getAddonInfo("name"), text,
        xbmcgui.NOTIFICATION_INFO, 4000)


class DanmuPlayer(xbmc.Player):
    def __init__(self):
        super(DanmuPlayer, self).__init__()
        self.current_file = None
        self.processed_file = None

    def onAVStarted(self):
        self.current_file = self.getPlayingFile()
        monitor = xbmc.Monitor()
        # Give the info tag a moment to populate.
        for _ in range(10):
            if monitor.waitForAbort(0.3) or not self.isPlaying():
                return
            if self.getVideoInfoTag().getTitle():
                break
        self._process()

    def onPlayBackStopped(self):
        self.current_file = None
        self.processed_file = None

    def onPlayBackEnded(self):
        self.current_file = None
        self.processed_file = None

    def _process(self):
        if not kodiutil.get_bool("auto_enable", True):
            return
        playing_file = self.getPlayingFile()
        if not playing_file or playing_file == self.processed_file:
            return
        self.processed_file = playing_file
        if not kodiutil.get_setting("api_url"):
            kodiutil.log("api_url not configured, skipping auto danmu")
            return
        tag = self.getVideoInfoTag()
        filename = os.path.basename(playing_file)
        try:
            filename = xbmc.getInfoLabel("Player.Filename")
        except Exception:
            pass
        info = {
            "tvshow": tag.getTVShowTitle(),
            "title": tag.getTitle(),
            "originaltitle": tag.getOriginalTitle(),
            "season": tag.getSeason(),
            "episode": tag.getEpisode(),
            "filename": os.path.splitext(filename)[0] if filename else "",
        }
        kodiutil.log("auto danmu for %s" % info)
        try:
            match = kodiutil.auto_match(info)
            if not match:
                if kodiutil.get_bool("show_notice", True):
                    notify(32011)
                return
            path, count = kodiutil.build_ass_with_fallback(info, match)
        except DanmuApiError as exc:
            kodiutil.log("auto danmu failed: %s" % exc)
            if kodiutil.get_bool("show_notice", True):
                notify(32012)
                # A second toast with the short reason, so a screenshot
                # of the failure is enough to diagnose it remotely.
                notify(32014, str(exc)[:48])
            return
        if self.isPlaying() and self.getPlayingFile() == playing_file:
            self.setSubtitles(path)
            if kodiutil.get_bool("show_notice", True):
                notify(32010, count)
            kodiutil.log("attached %d danmu from %s" % (count, path))


def main():
    player = DanmuPlayer()
    monitor = xbmc.Monitor()
    while not monitor.abortRequested():
        if monitor.waitForAbort(1):
            break


if __name__ == "__main__":
    main()
