import io
import json
import unittest
import urllib.error
from freellm_fallback import clear_cooldowns, freellm_json

class FakeResponse:
    def __init__(self, body): self.body = body
    def __enter__(self): return self
    def __exit__(self, *args): return False
    def read(self): return self.body

def ok(payload):
    return FakeResponse(json.dumps({"choices":[{"message":{"content":json.dumps(payload)}}]}).encode())

class FreeLLMFallbackTests(unittest.TestCase):
    def setUp(self): clear_cooldowns()
    def test_first_provider_success_returns_json_object(self):
        cfg={"first":{"enabled":True,"baseURL":"https://one.example/v1","apiKey":"secret-one","preferredModels":["m1"]}}
        result=freellm_json("return json",config=cfg,opener=lambda req,timeout: ok({"topic":"बचत"}))
        self.assertEqual(result,{"topic":"बचत"})
    def test_rate_limited_provider_fails_over_without_exposing_key(self):
        cfg={
          "limited":{"enabled":True,"baseURL":"https://one.example/v1","apiKey":"do-not-log-this","preferredModels":["m1"]},
          "working":{"enabled":True,"baseURL":"https://two.example/v1","apiKey":"secret-two","preferredModels":["m2"]}}
        calls=[]
        def opener(req,timeout):
            calls.append(req.full_url)
            if "one.example" in req.full_url:
                raise urllib.error.HTTPError(req.full_url,429,"rate limited",{"Retry-After":"30"},io.BytesIO(b"private response"))
            return ok({"topic":"fallback"})
        self.assertEqual(freellm_json("prompt",config=cfg,opener=opener),{"topic":"fallback"})
        self.assertEqual(len(calls),2)
    def test_disabled_or_incomplete_provider_is_skipped(self):
        cfg={"off":{"enabled":False,"baseURL":"https://x.example/v1","apiKey":"x","models":["m"]},
             "incomplete":{"enabled":True,"baseURL":"https://y.example/v1","preferredModels":["m"]}}
        with self.assertRaisesRegex(RuntimeError,"No enabled FreeLLM providers"):
            freellm_json("prompt",config=cfg,opener=lambda *a,**k:self.fail("must not call"))
    def test_markdown_json_fence_is_parsed(self):
        cfg={"p":{"baseURL":"https://p.example/v1","apiKey":"k","models":["m"]}}
        body={"choices":[{"message":{"content":"```json\n{\"ok\":true}\n```"}}]}
        result=freellm_json("prompt",config=cfg,opener=lambda *a,**k:FakeResponse(json.dumps(body).encode()))
        self.assertEqual(result,{"ok":True})

if __name__ == "__main__": unittest.main()
