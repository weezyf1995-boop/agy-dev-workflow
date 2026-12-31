#!/usr/bin/env python3
"""End-to-end unit tests for Antigravity lifecycle hooks (`scripts/*.py`)."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(REPO_ROOT, "scripts")


def run_hook(script_name, payload, env_extra=None):
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    if env_extra:
        env.update(env_extra)
    p = subprocess.run(
        [sys.executable, "-B", os.path.join(SCRIPTS, script_name)],
        input=json.dumps(payload),
        capture_output=True,
        text=True,
        env=env,
        timeout=15,
    )
    if p.returncode != 0:
        raise AssertionError(f"{script_name} exited {p.returncode}: {p.stderr}")
    return json.loads(p.stdout)


class TestSecretGuard(unittest.TestCase):
    def test_denies_env_and_secrets_allows_env_example(self):
        with tempfile.TemporaryDirectory() as d:
            # Deny .env on view_file
            res = run_hook("secret_guard.py", {
                "hookEventName": "PreToolUse",
                "cwd": d,
                "toolCall": {"name": "view_file", "args": {"AbsolutePath": os.path.join(d, ".env")}},
            })
            self.assertEqual(res.get("decision"), "deny")

            # Allow .env.example on view_file
            res = run_hook("secret_guard.py", {
                "hookEventName": "PreToolUse",
                "cwd": d,
                "toolCall": {"name": "view_file", "args": {"AbsolutePath": os.path.join(d, ".env.example")}},
            })
            self.assertNotEqual(res.get("decision"), "deny")

            # Deny **/secrets/** on write_to_file
            res = run_hook("secret_guard.py", {
                "hookEventName": "PreToolUse",
                "cwd": d,
                "toolCall": {"name": "write_to_file", "args": {"TargetFile": os.path.join(d, "config/secrets/prod.json")}},
            })
            self.assertEqual(res.get("decision"), "deny")

            # Deny ~/.ssh/id_rsa via run_command
            res = run_hook("secret_guard.py", {
                "hookEventName": "PreToolUse",
                "cwd": d,
                "toolCall": {"name": "run_command", "args": {"CommandLine": "cat ~/.ssh/id_rsa", "Cwd": d}},
            })
            self.assertEqual(res.get("decision"), "deny")

    def test_denies_force_push_branch_delete_and_no_verify_allows_ff_push(self):
        with tempfile.TemporaryDirectory() as d:
            for bad_cmd in (
                "git push --force origin main",
                "git push -f origin main",
                "git push origin +HEAD:main",
                "git push origin --delete feat",
                "git push origin :feat",
                "git commit -m 'msg' --no-verify",
                "git commit -nm 'msg'",
            ):
                res = run_hook("secret_guard.py", {
                    "hookEventName": "PreToolUse",
                    "cwd": d,
                    "toolCall": {"name": "run_command", "args": {"CommandLine": bad_cmd, "Cwd": d}},
                })
                self.assertEqual(res.get("decision"), "deny", f"Expected deny for: {bad_cmd}")

            # Fast-forward push to main is allowed
            res = run_hook("secret_guard.py", {
                "hookEventName": "PreToolUse",
                "cwd": d,
                "toolCall": {"name": "run_command", "args": {"CommandLine": "git push origin main", "Cwd": d}},
            })
            self.assertNotEqual(res.get("decision"), "deny")


class TestFrozenTripwire(unittest.TestCase):
    def test_denies_frozen_core_until_overridden_and_clears(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = os.path.join(tmp, "repo")
            state = os.path.join(tmp, "state")
            os.makedirs(repo)
            subprocess.run(["git", "init", "-q", "-b", "main"], cwd=repo, check=True)
            frozen_py = os.path.join(repo, "payments.py")
            normal_py = os.path.join(repo, "ui.py")
            with open(frozen_py, "w", encoding="utf-8") as f:
                f.write("# FROZEN CORE: money movement\ndef charge(): pass\n")
            with open(normal_py, "w", encoding="utf-8") as f:
                f.write("def render(): pass\n")

            env = {"AGY_WORKFLOW_STATE": state}

            # Normal file allowed
            res = run_hook("frozen_tripwire.py", {
                "hookEventName": "PreToolUse",
                "cwd": repo,
                "toolCall": {"name": "replace_file_content", "args": {"TargetFile": normal_py}},
            }, env)
            self.assertNotEqual(res.get("decision"), "deny")

            # Frozen file denied
            res = run_hook("frozen_tripwire.py", {
                "hookEventName": "PreToolUse",
                "cwd": repo,
                "toolCall": {"name": "replace_file_content", "args": {"TargetFile": frozen_py}},
            }, env)
            self.assertEqual(res.get("decision"), "deny")
            self.assertIn("payments.py", res.get("reason", ""))

            # User submits `frozen override payments.py` on PreInvocation (invocationNum == 0)
            res = run_hook("frozen_tripwire.py", {
                "hookEventName": "PreInvocation",
                "invocationNum": 0,
                "cwd": repo,
                "lastUserInput": "frozen override payments.py",
            }, env)
            self.assertEqual(res.get("terminationBehavior"), "terminate")

            # Frozen file now allowed!
            res = run_hook("frozen_tripwire.py", {
                "hookEventName": "PreToolUse",
                "cwd": repo,
                "toolCall": {"name": "replace_file_content", "args": {"TargetFile": frozen_py}},
            }, env)
            self.assertNotEqual(res.get("decision"), "deny")

            # Clear override
            res = run_hook("frozen_tripwire.py", {
                "hookEventName": "PreInvocation",
                "invocationNum": 0,
                "cwd": repo,
                "lastUserInput": "frozen override clear",
            }, env)
            self.assertEqual(res.get("terminationBehavior"), "terminate")

            # Denied again
            res = run_hook("frozen_tripwire.py", {
                "hookEventName": "PreToolUse",
                "cwd": repo,
                "toolCall": {"name": "replace_file_content", "args": {"TargetFile": frozen_py}},
            }, env)
            self.assertEqual(res.get("decision"), "deny")


class TestContextGuard(unittest.TestCase):
    def test_blocks_past_400k_allows_relay_and_override(self):
        with tempfile.TemporaryDirectory() as tmp:
            state = os.path.join(tmp, "state")
            transcript = os.path.join(tmp, "transcript.jsonl")
            with open(transcript, "w", encoding="utf-8") as f:
                f.write(json.dumps({"usageMetadata": {"promptTokenCount": 420_000}}) + "\n")
            env = {"AGY_WORKFLOW_STATE": state}

            # Normal prompt past 400k -> terminated with errorMessage
            res = run_hook("context_guard.py", {
                "hookEventName": "PreInvocation",
                "invocationNum": 0,
                "conversationId": "conv-1",
                "transcriptPath": transcript,
                "lastUserInput": "build another feature",
            }, env)
            self.assertEqual(res.get("terminationBehavior"), "terminate")

            # invoke_subagent past 400k -> denied
            res = run_hook("context_guard.py", {
                "hookEventName": "PreToolUse",
                "conversationId": "conv-1",
                "transcriptPath": transcript,
                "toolCall": {"name": "invoke_subagent", "args": {}},
            }, env)
            self.assertEqual(res.get("decision"), "deny")

            # `relay` -> allowed and injects relay instructions
            res = run_hook("context_guard.py", {
                "hookEventName": "PreInvocation",
                "invocationNum": 0,
                "conversationId": "conv-1",
                "transcriptPath": transcript,
                "lastUserInput": "relay",
            }, env)
            self.assertEqual(res.get("terminationBehavior"), "")
            self.assertTrue(res.get("injectSteps"))

            # `override finish landing` -> grants +100k override
            res = run_hook("context_guard.py", {
                "hookEventName": "PreInvocation",
                "invocationNum": 0,
                "conversationId": "conv-1",
                "transcriptPath": transcript,
                "lastUserInput": "override finish landing",
            }, env)
            self.assertEqual(res.get("terminationBehavior"), "")

            # Under override, invoke_subagent is allowed again
            res = run_hook("context_guard.py", {
                "hookEventName": "PreToolUse",
                "conversationId": "conv-1",
                "transcriptPath": transcript,
                "toolCall": {"name": "invoke_subagent", "args": {}},
            }, env)
            self.assertNotEqual(res.get("decision"), "deny")

    def _invoke(self, tmp, lines, prompt, conv="conv-1"):
        transcript = os.path.join(tmp, "transcript.jsonl")
        with open(transcript, "w", encoding="utf-8") as f:
            for line in lines:
                f.write(json.dumps(line) + "\n")
        return run_hook("context_guard.py", {
            "hookEventName": "PreInvocation",
            "invocationNum": 0,
            "conversationId": conv,
            "transcriptPath": transcript,
            "lastUserInput": prompt,
        }, {"AGY_WORKFLOW_STATE": os.path.join(tmp, "state")})

    def test_counts_agy_transcript_token_fields_not_file_size(self):
        usage = {"type": "PLANNER_RESPONSE", "input_tokens": 2944, "cache_read_tokens": 56220}
        bulk = {"type": "GENERIC", "content": "x" * 1_800_000}
        with tempfile.TemporaryDirectory() as tmp:
            # 59k real tokens in a file whose size / 4 is past the stop
            self.assertEqual(self._invoke(tmp, [usage, bulk], "go on"), {})
        with tempfile.TemporaryDirectory() as tmp:
            # The usage line sits further back than the tail read
            self.assertEqual(self._invoke(tmp, [usage, bulk, bulk], "go on"), {})
        with tempfile.TemporaryDirectory() as tmp:
            big = dict(usage, cache_read_tokens=420_000)
            res = self._invoke(tmp, [big], "go on")
            self.assertEqual(res.get("terminationBehavior"), "terminate")

    def test_refuses_a_prompt_once_then_lets_background_wakes_through(self):
        big = [{"input_tokens": 3000, "cache_read_tokens": 420_000}]
        with tempfile.TemporaryDirectory() as tmp:
            first = self._invoke(tmp, big, "build another feature")
            self.assertEqual(first.get("terminationBehavior"), "terminate")
            # agy wakes the conversation to deliver a worker's message: same
            # lastUserInput. Terminating again would never deliver it.
            for _ in range(2):
                wake = self._invoke(tmp, big, "build another feature")
                self.assertEqual(wake.get("terminationBehavior"), "")
                self.assertIn("no new work", json.dumps(wake["injectSteps"]))
            # A different prompt, or another conversation, is still refused
            res = self._invoke(tmp, big, "build something else")
            self.assertEqual(res.get("terminationBehavior"), "terminate")
            res = self._invoke(tmp, big, "build something else", conv="conv-2")
            self.assertEqual(res.get("terminationBehavior"), "terminate")


class TestSuiteTripwire(unittest.TestCase):
    def test_stop_blocks_red_main_up_to_cap_and_records_green(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = os.path.join(tmp, "repo")
            state = os.path.join(tmp, "state")
            os.makedirs(os.path.join(repo, ".agents"))
            subprocess.run(["git", "init", "-q", "-b", "main"], cwd=repo, check=True)
            git_env = dict(
                os.environ,
                GIT_AUTHOR_NAME="t",
                GIT_AUTHOR_EMAIL="t@e.invalid",
                GIT_COMMITTER_NAME="t",
                GIT_COMMITTER_EMAIL="t@e.invalid",
            )
            flag_file = os.path.join(tmp, "pass_flag")
            with open(os.path.join(repo, ".agents", "checks.json"), "w", encoding="utf-8") as f:
                json.dump({"full": f"test -f {flag_file}", "lint": "exit 1"}, f)
            subprocess.run(["git", "add", "-A"], cwd=repo, check=True, env=git_env)
            subprocess.run(["git", "commit", "-q", "-m", "init"], cwd=repo, check=True, env=git_env)

            env = {"AGY_WORKFLOW_STATE": state}
            stop_payload = {
                "hookEventName": "Stop",
                "conversationId": "conv-suite",
                "cwd": repo,
                "workspacePaths": [repo],
                "terminationReason": "NO_TOOL_CALL",
            }

            # 1st red Stop -> decision: continue
            r1 = run_hook("suite_tripwire.py", stop_payload, env)
            self.assertEqual(r1.get("decision"), "continue")

            # 2nd red Stop -> decision: continue
            r2 = run_hook("suite_tripwire.py", stop_payload, env)
            self.assertEqual(r2.get("decision"), "continue")

            # 3rd Stop -> cap reached, lets stop through (decision: allow)
            r3 = run_hook("suite_tripwire.py", stop_payload, env)
            self.assertEqual(r3.get("decision"), "allow")

            # New session when check passes -> decision: allow & tree recorded green
            open(flag_file, "w").close()
            stop_payload["conversationId"] = "conv-suite-2"
            r4 = run_hook("suite_tripwire.py", stop_payload, env)
            self.assertEqual(r4.get("decision"), "allow")

            # PostToolUse lint failure queues notice and PreInvocation flushes it
            app_py = os.path.join(repo, "app.py")
            with open(app_py, "w", encoding="utf-8") as f:
                f.write("x = 1\n")
            run_hook("suite_tripwire.py", {
                "hookEventName": "PostToolUse",
                "conversationId": "conv-lint",
                "cwd": repo,
                "workspacePaths": [repo],
                "toolCall": {"name": "write_to_file", "args": {"TargetFile": app_py}},
            }, env)
            flush = run_hook("suite_tripwire.py", {
                "hookEventName": "PreInvocation",
                "conversationId": "conv-lint",
                "invocationNum": 1,
            }, env)
            self.assertTrue(flush.get("injectSteps"))
            self.assertIn("./app.py", flush["injectSteps"][0]["systemMessage"]["systemMessage"])


if __name__ == "__main__":
    unittest.main()
