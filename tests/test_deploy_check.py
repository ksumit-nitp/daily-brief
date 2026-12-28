import json
import os
import sys
import unittest

from sandbox import REPO

sys.path.insert(0, os.path.join(REPO, "bin"))
import render

PROOF = {"contains_pr": "yes", "result": "succeeded", "version": "ccc3333", "environment": "production", "full_rollout": True,
         "proof": "compare is ahead", "url": "https://github.com/example/checkout-api/actions/runs/9", "source_name": "GitHub"}


def page(deploy=None):
    item = {"label": "Checkout", "title": "Retry payment capture, checkout-api", "stage": "ready", "state": "Merged",
            "next_step": "Check the deploy.", "source_url": "https://github.com/example/checkout-api/pull/41", "source_name": "GitHub"}
    if deploy is not None:
        item["deploy"] = deploy
    return render.render_in_progress({"in_progress": [item]})


class DeployStateTest(unittest.TestCase):
    def state(self, **changes):
        return render.deploy_state({key: value for key, value in dict(PROOF, **changes).items() if value is not None})

    def test_proof_decides_the_state(self):
        self.assertEqual(self.state(), "deployed")
        self.assertEqual(self.state(result="paused"), "paused")
        self.assertEqual(self.state(result="failed"), "failed")
        self.assertEqual(self.state(contains_pr="no"), "not_deployed")

    def test_later_release_without_proof_is_unknown(self):
        self.assertEqual(self.state(contains_pr="unknown"), "unknown")
        self.assertEqual(self.state(contains_pr=None), "unknown")

    def test_claim_without_a_version_a_link_or_a_proof_is_unknown(self):
        for key in ("version", "url", "proof"):
            for value in (None, "", " "):
                with self.subTest(key=key, value=value):
                    self.assertEqual(self.state(**{key: value}), "unknown")
        self.assertEqual(self.state(url="http://example.com"), "unknown")

    def test_success_without_a_complete_production_rollout_is_unknown(self):
        self.assertEqual(self.state(environment="staging"), "unknown")
        self.assertEqual(self.state(full_rollout=False), "unknown")
        self.assertEqual(self.state(full_rollout=None), "unknown")

    def test_unknown_result_is_unknown(self):
        self.assertEqual(self.state(result="unknown"), "unknown")
        self.assertEqual(self.state(result="done"), "unknown")

    def test_bad_shape_is_unknown(self):
        self.assertEqual(render.deploy_state("deployed"), "unknown")


class DeployPageTest(unittest.TestCase):
    def test_page_shows_the_state_and_its_evidence(self):
        html = page(PROOF)
        self.assertIn(">Deployed</span>", html)
        self.assertIn('href="https://github.com/example/checkout-api/actions/runs/9"', html)
        self.assertIn("production, ccc3333: compare is ahead", html)

    def test_unknown_keeps_the_link_that_was_found(self):
        html = page(dict(PROOF, contains_pr="unknown"))
        self.assertIn(">Deploy unknown</span>", html)
        self.assertNotIn(">Deployed</span>", html)
        self.assertIn("actions/runs/9", html)

    def test_unknown_without_a_link_has_no_evidence_link(self):
        html = page({"contains_pr": "unknown", "result": "unknown"})
        self.assertIn(">Deploy unknown</span>", html)
        self.assertNotIn("Deploy evidence", html)

    def test_item_without_a_deploy_has_no_state(self):
        self.assertNotIn('class="deploy"', page())

    def test_full_commit_is_short_on_the_page(self):
        self.assertIn("production, ccccccc: ", page(dict(PROOF, version="c" * 40)))
        self.assertIn("production, v2.14.0-ccccccc: ", page(dict(PROOF, version="v2.14.0-ccccccc")))

    def test_text_is_escaped(self):
        self.assertNotIn("<b>", page(dict(PROOF, proof="<b>", version="<b>", environment="<b>")))

    def test_schema_makes_the_agent_say_what_it_does_not_know(self):
        with open(os.path.join(REPO, "schema", "brief.schema.json"), encoding="utf-8") as source:
            schema = json.load(source)
        deploy = schema["definitions"]["deploy"]
        for fields in (schema["definitions"]["item"], schema["properties"]["in_progress"]["items"]):
            self.assertEqual(fields["properties"]["deploy"], {"$ref": "#/definitions/deploy"})
        self.assertEqual(deploy["required"], ["contains_pr", "result"])
        self.assertIn("unknown", deploy["properties"]["contains_pr"]["enum"])
        self.assertIn("unknown", deploy["properties"]["result"]["enum"])


if __name__ == "__main__":
    unittest.main()
