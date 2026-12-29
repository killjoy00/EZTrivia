import copy
import json
import unittest

import ultttt_play_listing as tool

REQUEST = {"packageName": tool.PACKAGE, "mode": "apply", "ownerApproved": True,
           "title": "Ultimate Tic Tac Toe: 9 Boards",
           "shortDescription": "Tic tac toe on nine boards. Play a friend on one phone or beat the computer."}


class Response:
    def __init__(self, body, ok=True):
        self.body, self.ok, self.status_code, self.text = body, ok, 200 if ok else 403, "refused"
        self.content = b"x"

    def json(self):
        return self.body


class Play:
    """A pretend Google Play: edits are copies until they are committed."""

    def __init__(self, fail=None):
        self.live = {"en-US": {"language": "en-US", "title": "Old", "shortDescription": "Old", "fullDescription": "Long"},
                     "de-DE": {"language": "de-DE", "title": "Alt", "shortDescription": "Alt", "fullDescription": "Lang"}}
        self.edits, self.log, self.fail = {}, [], fail

    def request(self, method, url, timeout, json=None, params=None):
        path = url[len(tool.BASE):].strip("/")
        self.log.append((method, path, params))
        if self.fail and path.endswith(self.fail):
            return Response({}, ok=False)
        if not path:
            name = str(len(self.log))
            self.edits[name] = copy.deepcopy(self.live)
            return Response({"id": name})
        if path.endswith(":commit"):
            self.live = self.edits.pop(path[:-len(":commit")])
            return Response({})
        if path.endswith(":validate"):
            return Response({})
        edit, *rest = path.split("/")
        if rest == ["details"]:
            return Response({"defaultLanguage": "en-US"})
        if rest == ["listings"]:
            return Response({"listings": copy.deepcopy(list(self.edits[edit].values()))})
        if method == "PATCH":
            self.edits[edit][rest[1]].update(json)
        return Response({"images": []})

    def delete(self, url, timeout):
        self.edits.pop(url.rsplit("/", 1)[1])


class ListingTests(unittest.TestCase):
    def test_apply_changes_two_texts_and_nothing_else(self):
        play = Play()
        before = copy.deepcopy(play.live)
        tool.run(play, REQUEST)
        before["en-US"].update(title=REQUEST["title"], shortDescription=REQUEST["shortDescription"])
        self.assertEqual(play.live, before)
        self.assertEqual(play.edits, {})
        commit = [c for c in play.log if c[1].endswith(":commit")]
        self.assertEqual([c[2] for c in commit], [{"changesInReviewBehavior": "ERROR_IF_IN_REVIEW"}])

    def test_inspect_only_reads(self):
        play = Play()
        before = copy.deepcopy(play.live)
        tool.run(play, {**REQUEST, "mode": "inspect"})
        self.assertEqual((play.live, play.edits), (before, {}))
        self.assertFalse([c for c in play.log if c[0] == "PATCH" or c[1].endswith(":commit")])

    def test_running_again_changes_nothing(self):
        play = Play()
        tool.run(play, REQUEST)
        play.log.clear()
        tool.run(play, REQUEST)
        self.assertFalse([c for c in play.log if c[1].endswith(":commit")])

    def test_a_refused_change_leaves_no_open_edit(self):
        for step in ("listings/en-US", ":validate", ":commit"):
            play = Play(fail=step)
            before = copy.deepcopy(play.live)
            with self.assertRaises(SystemExit):
                tool.run(play, REQUEST)
            self.assertEqual((play.live, play.edits), (before, {}))

    def test_request_limits(self):
        tool.check_request(REQUEST)
        tool.check_request(json.loads((tool.Path(__file__).parents[1] / tool.REQUEST).read_text()))
        for bad in ({"title": "x" * 31}, {"title": ""}, {"shortDescription": "x" * 81}, {"mode": "go"},
                    {"packageName": "com.other"}, {"ownerApproved": False}):
            with self.assertRaises(SystemExit):
                tool.check_request({**REQUEST, **bad})


if __name__ == "__main__":
    unittest.main()
