"""Tests for the third reader that tries to prove each probable fault wrong.

Run: python3 -m unittest discover -s skills/pr-report/tests
Intent: SKIL-29 idea "a third reader that tries to prove each probable fault wrong, and can mark a fault but never hide
it", and the stricter checker of SKIL-55: a fault it calls wrong or harmless (the code does it, but no stated harm can
happen or the change means it) becomes a point only a person decides, with its reason; it never drops a point, lowers
a reading or lowers its rank. It decides whether the stated harm can happen, never how serious it is.
"""
import copy, json, os, shutil, subprocess, sys, tempfile, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "..", "scripts")]
import check, facts, page  # noqa: E402
from test_report import SERVICE, judgement, shop, till_change  # noqa: E402

WHY = "The room test moved into ChargeFor, so the fault is not there."


def verdict(j, said="wrong", why=WHY, number=1):
    place = j["places"][number - 1]
    return {"checks": [{"place": number, "stamp": check.third_stamp(place), "verdict": said, "reason": why}]}


class Third(unittest.TestCase):
    def setUp(self):
        self.repo = till_change(self)
        self.facts = facts.collect(self.repo.path, "change", shop())

    def build(self, j, third=None):
        return check.build(self.facts, j, self.repo.path, shop(), third=third)

    def test_a_cleared_fault_is_still_asked_as_a_point_for_a_person(self):
        """Wrong and harmless are treated alike, and the page says which the third reader found."""
        j = judgement()
        # Listed first, so only its kind ranks the fault above it: a cleared fault that lost its rank would fall below.
        # It holds one of the removed lines only, so the others are close because of the fault alone.
        j["places"].insert(0, dict(copy.deepcopy(j["places"][0]), title="Only a person can say", kind="decide",
                                   ranges=[{"path": SERVICE, "side": "old", "start": 5, "end": 5}]))
        plain = self.build(j, verdict(j, "confirmed", number=2))
        self.assertEqual([x["title"] for x in plain["places"]], [j["places"][1]["title"], "Only a person can say"])
        self.assertGreater(plain["places"][0]["lines"], 0)
        for said, chip in (("wrong", "A third reader thinks this is not a fault"),
                           ("harmless", "A third reader found no harm, or found it meant")):
            with self.subTest(said):
                cleared = self.build(j, verdict(j, said, number=2))
                p = cleared["places"][0]
                self.assertEqual((p["kind"], p["third"]), ("decide", {"verdict": said, "reason": WHY}))
                self.assertEqual(p["question"], j["places"][1]["question"])
                # Never dropped, never moved down, and its lines stay in the close reading.
                self.assertEqual([x["title"] for x in cleared["places"]], [x["title"] for x in plain["places"]])
                self.assertEqual(cleared["reading_line"], plain["reading_line"])
                self.assertEqual(cleared["counts"], plain["counts"])
                self.assertEqual((p["lines"], p["covered"]), (plain["places"][0]["lines"], plain["places"][0]["covered"]))
                self.assertFalse(p["below_line"])
                # The page still counts it among the likely faults a third reader looked at.
                self.assertEqual(cleared["faults"], 1)
                page.remember(cleared, self.repo.path)
                html = page.render(cleared)
                self.assertIn("Third reader: " + WHY, html)
                self.assertIn(chip, html)

    def test_a_confirmed_fault_stays_a_fault_and_says_so(self):
        j = judgement()
        model = self.build(j, verdict(j, "confirmed", "The room test is gone and nothing else asks for room."))
        self.assertEqual(model["places"][0]["kind"], "fault")
        page.remember(model, self.repo.path)
        self.assertIn("tried to prove this wrong and could not", page.render(model))

    def test_a_long_reason_is_shortened_and_marked_instead_of_costing_the_page(self):
        """Stated intent (1.9.0): the third reader is told 400 characters, and a longer reason is
        shortened and marked."""
        j = judgement()
        model = self.build(j, verdict(j, "confirmed", " ".join([WHY] * 12)))
        reason = model["places"][0]["third"]["reason"]
        self.assertLessEqual(len(reason), 400)
        self.assertTrue(reason.startswith(WHY))
        self.assertTrue(reason.endswith(" … (shortened)"), reason)
        # Cut between words, so the last one is whole.
        self.assertIn(reason[:-len(" … (shortened)")].split()[-1], WHY.split())
        page.remember(model, self.repo.path)
        self.assertIn("(shortened)", page.render(model))

    def test_a_reason_padded_past_400_characters_still_makes_the_page(self):
        """Stated intent (1.9.0): a long or padded third reader reason never leaves a report without its page."""
        reason = (WHY + " ") * 12
        reason = reason[:399] + "."
        j = judgement()
        model = self.build(j, verdict(j, "confirmed", " " + reason + "  \n"))
        self.assertEqual(model["places"][0]["third"]["reason"], reason)

    def test_the_page_says_when_no_third_reader_looked(self):
        j = judgement()
        for third, said in ((None, True), (verdict(j, "confirmed", "Nothing disproves it."), False)):
            model = self.build(j, third)
            page.remember(model, self.repo.path)
            self.assertEqual("No third reader tried to prove the likely faults wrong" in page.render(model), said)

    def test_a_verdict_that_does_not_fit_the_place_is_refused(self):
        j = judgement()
        stale = verdict(j)
        j["places"][0]["answer"] = "Another finding."
        missing = {"checks": []}
        other = verdict(j)
        other["checks"][0]["place"] = 2
        twice = verdict(j)
        twice["checks"] *= 2
        odd = verdict(j, "fine")
        for third, said in ((stale, "changed after the third reader"), (missing, "no verdict on fault place 1"),
                            (other, "not a fault"), (twice, "twice"), (odd, "confirmed, harmless, wrong or not_confirmed")):
            with self.subTest(said), self.assertRaisesRegex(check.Refused, said):
                self.build(copy.deepcopy(j), third)

    def test_the_third_reader_is_given_each_fault_without_its_question_or_answers(self):
        j = judgement()
        j["places"].append(dict(copy.deepcopy(j["places"][0]), title="A second one", kind="decide"))
        (given,) = check.third_input(j)
        self.assertEqual((given["place"], given["title"]), (1, j["places"][0]["title"]))
        self.assertEqual(set(given), {"place", "stamp", "title", "answer", "proof", "ranges"})
        self.assertEqual(given["stamp"], check.third_stamp(j["places"][0]))

    def test_the_script_writes_its_input_and_a_new_version_sets_it_aside(self):
        work = tempfile.mkdtemp(prefix="report-third-")
        self.addCleanup(shutil.rmtree, work)
        scripts = os.path.join(HERE, "..", "scripts")
        setup = os.path.join(HERE, "fixtures", "shop.json")

        def run(script, *args):
            return subprocess.run([sys.executable, os.path.join(scripts, script), *args], check=True,
                                  capture_output=True, text=True).stdout

        run("facts.py", "change", "--repo", self.repo.path, "--config", setup, "--out", work)
        with open(os.path.join(work, "judgement.json"), "w") as f:
            json.dump(judgement(), f)
        self.assertIn("1 probable fault for the third reader", run("third.py", work))
        with open(os.path.join(work, "third-input.json")) as f:
            self.assertEqual(json.load(f)["faults"][0]["place"], 1)
        with open(os.path.join(work, "third.json"), "w") as f:
            json.dump({"checks": []}, f)
        self.repo.commit("more", {SERVICE: "class Other {}\n"})
        run("facts.py", "change", "--repo", self.repo.path, "--config", setup, "--out", work)
        for name in ("third.json", "third-input.json"):
            self.assertFalse(os.path.exists(os.path.join(work, name)), name)


if __name__ == "__main__":
    unittest.main()
