# -*- coding: utf-8 -*-
"""danmu_api (LogVar) HTTP client. Pure stdlib, no Kodi imports.

Verified against huangxd-/danmu_api source (2026-12):
- POST {base}/api/v2/match            body {"fileName": "..."}
  -> {"success": true, "isMatched": bool,
      "matches": [{"episodeId": int, "animeId": int, "animeTitle": str,
                   "episodeTitle": str, "typeDescription": str}]}
- GET  {base}/api/v2/search/episodes?anime={title}&episode={n}
  -> {"success": true, "animes": [{"animeId": int, "animeTitle": str,
      "typeDescription": str,
      "episodes": [{"episodeId": int, "episodeTitle": str}]}]}
- GET  {base}/api/v2/comment/{episodeId}?format=json
  -> {"count": int, "comments": [{"cid": ..., "p": "time,mode,color,...",
                                   "m": "text"}]}
  p fields follow the dandanplay convention: mode 1 = scroll, 4 = bottom,
  5 = top; color is a decimal RGB integer (16777215 = white).

{base} is the user configured API base URL, including the TOKEN path
segment when the server uses one, e.g. http://192.168.1.10:9321/87654321
or https://danmu.example.com/mytoken
"""

import json
import urllib.parse
import urllib.request


class DanmuApiError(Exception):
    pass


class DanmuApi(object):
    def __init__(self, base_url, timeout=25, log=None):
        self.base = (base_url or "").strip().rstrip("/")
        self.timeout = timeout
        self._log = log or (lambda msg: None)

    def _request(self, method, path, body=None, timeout=None):
        if not self.base:
            raise DanmuApiError("API base URL is empty")
        url = self.base + path
        data = None
        headers = {"User-Agent": "Kodi-DanmuApi/0.1.0"}
        if body is not None:
            data = json.dumps(body).encode("utf-8")
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        self._log("danmu_api %s %s" % (method, url))
        try:
            with urllib.request.urlopen(req, timeout=timeout or self.timeout) as resp:
                raw = resp.read()
        except Exception as exc:  # network, HTTP errors, timeouts
            raise DanmuApiError(str(exc))
        text = raw.decode("utf-8", errors="replace")
        return text

    def _request_json(self, method, path, body=None, timeout=None):
        text = self._request(method, path, body, timeout=timeout)
        try:
            return json.loads(text)
        except ValueError:
            raise DanmuApiError("Server did not return JSON: %s" % text[:120])

    def match(self, file_name):
        """Return the first match dict for a file name, or None.

        danmu_api match queries many sources sequentially; measured on a
        long-running show (Detective Conan TV episode) it can take 40+ s,
        well over a normal HTTP timeout, so use a long timeout. No retry:
        a candidate that timed out once would very likely time out again,
        and the caller walks a whole list of candidates.
        """
        data = self._request_json(
            "POST", "/api/v2/match", {"fileName": file_name}, timeout=120)
        if not data or not data.get("success", True):
            return None
        matches = data.get("matches") or []
        if matches:
            return matches[0]
        return None

    def search_episodes(self, anime, episode=None):
        """Return a flat list of episode dicts with anime info merged in."""
        query = {"anime": anime}
        if episode:
            query["episode"] = str(episode)
        path = "/api/v2/search/episodes?" + urllib.parse.urlencode(query)
        data = self._request_json("GET", path, timeout=60)
        results = []
        for item in (data or {}).get("animes") or []:
            for ep in item.get("episodes") or []:
                results.append({
                    "episodeId": ep.get("episodeId"),
                    "episodeTitle": ep.get("episodeTitle") or "",
                    "animeId": item.get("animeId"),
                    "animeTitle": item.get("animeTitle") or "",
                    "typeDescription": item.get("typeDescription") or "",
                })
        return results

    def get_comments(self, episode_id):
        """Return the raw comment list for an episode.

        If the server is configured to answer ASS instead of JSON, the
        decoded ASS text is returned as a string instead of a list.
        """
        path = "/api/v2/comment/%s?format=json" % urllib.parse.quote(str(episode_id))
        text = self._request("GET", path, timeout=60)
        stripped = text.lstrip()
        if stripped.startswith("[Script Info"):
            return text
        try:
            data = json.loads(text)
        except ValueError:
            raise DanmuApiError("Server did not return JSON comments: %s" % text[:120])
        return data.get("comments") or []
