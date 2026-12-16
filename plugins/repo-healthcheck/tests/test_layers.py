"""Tests for the dimensions deadcode, testdepth and evals, the assurance signal and the layers.

detect.py facts are made from fixture repositories in temporary directories; score.py rules are
fed with inline detect JSON.

Run: python -m unittest discover -s plugins/repo-healthcheck/tests
"""

import unittest

from test_render import render, rec, sample_findings, sample_score
from test_render import row as render_row

from test_detect import Fixture, detect
from test_score import cfg_row, ci_row, det, dim, gap_ids, run, score, sub


def code(lines, text="x = 1"):
    return "".join("%s\n" % text for _ in range(lines))


# --------------------------------------------------------------------------
# detect.py: test techniques
# --------------------------------------------------------------------------

class TestTechniqueFacts(Fixture):
    def techniques(self, path="."):
        return [(t["technique"], t["tool"], t["file"], t["how"]) for t in self.sub(self.run_detect(), path)["test_techniques"]]

    def test_python_dependencies(self):
        self.write("pyproject.toml", """
            [project]
            name = "demo"
            dependencies = ["requests"]
            [project.optional-dependencies]
            test = ["hypothesis>=6", "syrupy", "pact-python", "atheris", "mutmut"]
        """)
        self.write("app.py", code(5))
        self.assertEqual(self.techniques(), [
            ("contract", "pact", "pyproject.toml", "dependency"), ("fuzz", "atheris", "pyproject.toml", "dependency"),
            ("mutation", "mutmut", "pyproject.toml", "dependency"),
            ("property", "hypothesis", "pyproject.toml", "dependency"),
            ("snapshot", "syrupy", "pyproject.toml", "dependency")])

    def test_a_name_in_prose_is_not_a_dependency(self):
        self.write("pyproject.toml", """
            [project]
            name = "demo"
            description = "tests with hypothesis and syrupy are planned"
            dependencies = ["requests"]
        """)
        self.write("app.py", code(5))
        self.assertEqual(self.techniques(), [])

    def test_requirements_file_and_a_similar_name(self):
        self.write("requirements-dev.txt", "pytest\nhypothesis==6.1\n# syrupy\nhypothesis-extras\n")
        self.write("app.py", code(5))
        self.assertEqual(self.techniques(), [("property", "hypothesis", "requirements-dev.txt", "dependency")])

    def test_npm_dependencies_and_scoped_prefixes(self):
        self.write("package.json", """
            {"name": "demo", "devDependencies": {"fast-check": "^3", "@pact-foundation/pact": "^12",
             "@stryker-mutator/core": "^8", "fast-checker": "1"}}
        """)
        self.write("index.js", code(5, "let x = 1;"))
        self.assertEqual(self.techniques(), [
            ("contract", "pact", "package.json", "dependency"), ("mutation", "stryker", "package.json", "dependency"),
            ("property", "fast-check", "package.json", "dependency")])

    def test_cargo_dependencies_and_cargo_fuzz(self):
        self.write("Cargo.toml", """
            [package]
            name = "demo"
            [dev-dependencies]
            proptest = "1"
            insta = { version = "1" }
            quickcheck_macros = "1"
            [package.metadata]
            description = "proptest is nice"
        """)
        self.write("fuzz/Cargo.toml", """
            [package]
            name = "demo-fuzz"
            [package.metadata]
            cargo-fuzz = true
        """)
        self.write("src/lib.rs", "fn main() {}\n" * 5)
        self.assertEqual(sorted((t[0], t[1]) for t in self.techniques()),
                         [("fuzz", "cargo-fuzz"), ("property", "proptest"), ("property", "quickcheck"),
                          ("snapshot", "insta")])

    def test_cargo_fuzz_by_libfuzzer_sys(self):
        self.write("Cargo.toml", "[package]\nname = \"demo\"\n[dependencies]\nlibfuzzer-sys = \"0.4\"\n")
        self.write("src/lib.rs", "fn main() {}\n")
        self.assertEqual(self.techniques(), [("fuzz", "cargo-fuzz", "Cargo.toml", "dependency")])

    def test_go_modules_fuzz_function_and_golden_files(self):
        self.write("go.mod", "module x\n\nrequire (\n\tpgregory.net/rapid v1.0.0\n\tgithub.com/pact-foundation/pact-go/v2 v2.0.0\n)\n")
        self.write("a.go", "package a\n")
        self.write("a_test.go", "package a\n\nfunc FuzzParse(f *testing.F) {\n}\n")
        self.write("testdata/x.golden", "ok\n")
        got = self.techniques()
        self.assertIn(("property", "rapid", "go.mod", "dependency"), got)
        self.assertIn(("contract", "pact", "go.mod", "dependency"), got)
        self.assertIn(("fuzz", "go-fuzz", "a_test.go", "test"), got)
        self.assertIn(("snapshot", "golden-files", "testdata/x.golden", "folder"), got)

    def test_a_go_function_that_is_not_a_fuzz_target_does_not_count(self):
        self.write("go.mod", "module x\n")
        self.write("a_test.go", "package a\n\nfunc FuzzHelper(t *testing.T) {\n}\n")
        self.assertEqual(self.techniques(), [])

    def test_javascript_snapshots_in_tests_and_folders(self):
        self.write("package.json", '{"name": "demo"}')
        self.write("src/a.test.js", "expect(x).toMatchSnapshot();\n")
        self.write("src/__snapshots__/a.test.js.snap", "exports[`x`] = 1;\n")
        self.write("src/b.test.js", "expect(x).toBe(1);\n")
        got = self.techniques()
        self.assertIn(("snapshot", "jest-snapshot", "src/a.test.js", "test"), got)
        self.assertIn(("snapshot", "snapshot-files", "src/__snapshots__/a.test.js.snap", "folder"), got)
        self.assertEqual(len(got), 2)

    def test_jvm_build_files(self):
        self.write("pom.xml", "<project><dependencies><dependency><groupId>net.jqwik</groupId></dependency>"
                              "<!-- pitest later --></dependencies></project>\n")
        self.write("src/main/java/A.java", "class A {}\n")
        got = self.techniques()
        self.assertIn(("property", "jqwik", "pom.xml", "dependency"), got)

    def test_mutation_tool_config_is_a_technique(self):
        self.write("package.json", '{"name": "demo"}')
        self.write("stryker.conf.json", "{}")
        self.write("index.js", code(3, "let x = 1;"))
        self.assertEqual(self.techniques(), [("mutation", "stryker", "stryker.conf.json", "config")])

    def test_members_count_for_the_workspace_root_and_alone(self):
        self.write("Cargo.toml", "[workspace]\nmembers = [\"a\", \"b\"]\n")
        self.write("a/Cargo.toml", "[package]\nname = \"a\"\n[dev-dependencies]\nproptest = \"1\"\n")
        self.write("b/Cargo.toml", "[package]\nname = \"b\"\n")
        self.write("a/src/lib.rs", "fn a() {}\n")
        self.write("b/src/lib.rs", "fn b() {}\n")
        result = self.run_detect()
        self.assertEqual([t["tool"] for t in self.sub(result)["test_techniques"]], ["proptest"])
        members = {m["path"]: [t["tool"] for t in m["test_techniques"]] for m in self.sub(result)["members"]}
        self.assertEqual(members, {"a": ["proptest"], "b": []})


class MutationCiRows(Fixture):
    def ci(self, command):
        self.write(".github/workflows/mutation.yml", """
            on:
              schedule:
                - cron: "0 3 * * 1"
            jobs:
              m:
                runs-on: ubuntu-latest
                steps:
                  - run: %s
        """ % command)
        result = self.run_detect()
        return sorted((row["tool"], row["category"]) for f in result["ci"]["files"] for row in f["tools"])

    def test_commands(self):
        self.assertEqual(self.ci("mutmut run"), [("mutmut", "mutation")])
        self.assertEqual(self.ci("npx stryker run"), [("stryker", "mutation")])
        self.assertEqual(self.ci("cargo mutants --in-place"), [("cargo-mutants", "mutation")])
        self.assertEqual(self.ci("./mvnw org.pitest:pitest-maven:mutationCoverage"), [("pitest", "mutation")])
        self.assertEqual(self.ci("gremlins unleash"), [("gremlins", "mutation")])
        self.assertEqual(self.ci("go-mutesting ./..."), [("go-mutesting", "mutation")])

    def test_a_command_that_only_installs_the_tool_is_no_run(self):
        self.assertEqual(self.ci("pip install mutmut"), [])


# --------------------------------------------------------------------------
# detect.py: LLM SDKs, evals, assurance
# --------------------------------------------------------------------------

class LlmSdkFacts(Fixture):
    def sdks(self):
        return [(s["sdk"], s["file"]) for s in self.sub(self.run_detect())["llm_sdks"]]

    def test_python_sdks_and_prefixes(self):
        self.write("requirements.txt", "anthropic>=0.30\nlangchain-community\nllama-index-core==0.10\nrequests\n")
        self.write("app.py", code(5))
        self.assertEqual(self.sdks(), [("anthropic", "requirements.txt"), ("langchain", "requirements.txt"),
                                       ("llama-index", "requirements.txt")])

    def test_a_package_that_only_wraps_a_sdk_is_not_the_sdk(self):
        self.write("requirements.txt", "openai-whisper\nopenai-agents-helper\n")
        self.write("app.py", code(5))
        self.assertEqual(self.sdks(), [])

    def test_npm_sdks(self):
        self.write("package.json", '{"name": "d", "dependencies": {"@anthropic-ai/sdk": "1", "ai": "3", '
                                   '"@ai-sdk/openai": "1", "airtable": "1"}}')
        self.write("index.js", code(3, "let x = 1;"))
        self.assertEqual([s for s, _f in self.sdks()], ["@ai-sdk", "@anthropic-ai/sdk", "ai"])

    def test_a_package_called_ai_in_the_description_is_not_a_dependency(self):
        self.write("package.json", '{"name": "d", "description": "ai", "dependencies": {"left-pad": "1"}}')
        self.write("index.js", code(3, "let x = 1;"))
        self.assertEqual(self.sdks(), [])

    def test_go_rust_and_jvm(self):
        self.write("go.mod", "module x\n\nrequire github.com/sashabaranov/go-openai v1.0.0\n")
        self.write("a.go", "package a\n")
        self.write("Cargo.toml", "[package]\nname = \"x\"\n[dependencies]\nasync-openai = \"0.20\"\n")
        self.write("src/lib.rs", "fn a() {}\n")
        self.write("build.gradle.kts", 'dependencies { implementation("com.anthropic:anthropic-java:1.0") }\n')
        self.write("src/main/kotlin/A.kt", "class A\n")
        self.assertEqual([s for s, _f in self.sdks()], ["anthropic-java", "async-openai", "go-openai"])


class EvalFacts(Fixture):
    def evals(self):
        return [(e["tool"], e["file"], e["how"]) for e in self.run_detect()["evals"]]

    def test_config_dependency_and_folder(self):
        self.write("package.json", '{"name": "d", "devDependencies": {"promptfoo": "^0.50"}}')
        self.write("promptfooconfig.yaml", "prompts: []\n")
        self.write("evals/cases.json", "[]")
        self.write("index.js", code(3, "let x = 1;"))
        self.assertEqual(self.evals(), [("evals-folder", "evals/cases.json", "folder"),
                                        ("promptfoo", "package.json", "dependency"),
                                        ("promptfoo", "promptfooconfig.yaml", "config")])

    def test_python_dependencies(self):
        self.write("requirements.txt", "inspect-ai\ndeepeval\nragas\nbraintrust\nevals\n")
        self.write("app.py", code(3))
        self.assertEqual(sorted(t for t, _f, _h in self.evals()),
                         ["braintrust", "deepeval", "inspect-ai", "openai-evals", "ragas"])

    def test_a_folder_that_is_not_at_the_top_or_a_subproject_root_is_no_eval_folder(self):
        self.write("src/evals/a.py", "x = 1\n")
        self.write("app.py", code(3))
        self.assertEqual(self.evals(), [])

    def test_an_eval_folder_below_a_subproject_counts(self):
        self.write("svc/pyproject.toml", "[project]\nname = \"svc\"\n")
        self.write("svc/eval/run.py", "x = 1\n")
        self.write("svc/app.py", code(3))
        self.assertEqual(self.evals(), [("evals-folder", "svc/eval/run.py", "folder")])

    def test_a_script_in_an_eval_folder_is_a_ci_row(self):
        self.write("evals/run.py", "x = 1\n")
        self.write(".github/workflows/ci.yml", """
            on: [pull_request]
            jobs:
              e:
                runs-on: ubuntu-latest
                steps:
                  - run: python evals/run.py
        """)
        rows = [(r["tool"], r["category"], r.get("via_file")) for f in self.run_detect()["ci"]["files"]
                for r in f["tools"]]
        self.assertIn(("eval-script", "evals", "evals/run.py"), rows)

    def test_ci_rows_of_eval_tools(self):
        self.write(".github/workflows/ci.yml", """
            on: [pull_request]
            jobs:
              e:
                runs-on: ubuntu-latest
                steps:
                  - run: npx promptfoo eval
                  - run: inspect eval tasks/a.py
                  - run: deepeval test run tests/e.py
        """)
        rows = {(r["tool"], r["category"]) for f in self.run_detect()["ci"]["files"] for r in f["tools"]}
        self.assertTrue({("promptfoo", "evals"), ("inspect-ai", "evals"), ("deepeval", "evals")} <= rows)


class AssuranceFacts(Fixture):
    def assurance(self):
        return self.run_detect()["assurance"]

    def test_tla_files_and_whether_ci_runs_tlc(self):
        self.write("model/A.tla", "---- MODULE A ----\n====\n")
        self.write("app.py", code(3))
        self.assertEqual(self.assurance()["formal"], [{"kind": "tla", "tool": "tla+", "file": "model/A.tla", "line": 1,
                                                        "ci": False}])
        self.write(".github/workflows/ci.yml", """
            on: [pull_request]
            jobs:
              m:
                runs-on: ubuntu-latest
                steps:
                  - run: java -cp tla2tools.jar tlc2.TLC -config A.cfg model/A.tla
        """)
        self.assertTrue(self.assurance()["formal"][0]["ci"])

    def test_other_formal_files_and_dependencies(self):
        self.write("lean-toolchain", "leanprover/lean4:v4.0.0\n")
        self.write("spec.als", "sig A {}\n")
        self.write("x.dfy", "method M() {}\n")
        self.write("_CoqProject", "-R . X\n")
        self.write("requirements.txt", "z3-solver\nicontract\n")
        self.write("src/lib.rs", "#[kani::proof]\nfn p() {}\n")
        self.write("app.py", code(3))
        found = sorted((i["kind"], i["tool"]) for i in self.assurance()["formal"])
        self.assertEqual(found, [("alloy", "alloy"), ("contracts", "icontract"), ("coq", "coq"), ("dafny", "dafny"),
                                 ("lean", "lean"), ("rust-verifier", "kani"), ("smt", "z3")])

    def test_runtime_dependencies(self):
        self.write("requirements.txt", "opentelemetry-sdk\nprometheus-client\nsentry-sdk\nlaunchdarkly-server-sdk\n")
        self.write("Cargo.toml", "[package]\nname = \"x\"\n[dev-dependencies]\nmadsim = \"0.2\"\nturmoil = \"0.6\"\n")
        self.write("src/lib.rs", "fn a() {}\n")
        self.write("app.py", code(3))
        found = sorted((i["kind"], i["tool"]) for i in self.assurance()["runtime"])
        self.assertEqual(found, [("errors", "sentry"), ("feature-flags", "launchdarkly"), ("metrics", "prometheus"),
                                 ("observability", "opentelemetry"), ("simulation", "madsim"),
                                 ("simulation", "turmoil")])

    def test_hermetic_files_at_the_root_only(self):
        self.write("flake.nix", "{}\n")
        self.write("MODULE.bazel", "module(name = \"x\")\n")
        self.write(".devcontainer/devcontainer.json", "{}\n")
        self.write("sub/shell.nix", "{}\n")
        self.write("app.py", code(3))
        found = [(i["kind"], i["file"]) for i in self.assurance()["hermetic"]]
        self.assertEqual(found, [("bazel", "MODULE.bazel"), ("devcontainer", ".devcontainer/devcontainer.json"),
                                 ("nix", "flake.nix")])

    def test_nothing_found_is_three_empty_lists(self):
        self.write("app.py", code(3))
        self.assertEqual(self.assurance(), {"formal": [], "runtime": [], "hermetic": []})


# --------------------------------------------------------------------------
# score.py: deadcode
# --------------------------------------------------------------------------

class Deadcode(unittest.TestCase):
    def rule(self, d):
        row = dim(run(d), "deadcode")
        return row["level"], row["rule"]

    def test_not_applicable_for_a_small_subproject_and_for_scripts(self):
        self.assertEqual(self.rule(det([sub(loc=2999)])), (None, "deadcode.na"))
        self.assertEqual(dim(run(det([sub(loc=3000)])), "deadcode")["rule"], "deadcode.0")
        self.assertEqual(self.rule(det([sub(direct=0)])), (None, "deadcode.na"))
        self.assertNotIn("deadcode:.:deadcode.0", gap_ids(run(det([sub(loc=2999)]))))

    def test_java_and_kotlin_have_no_well_known_tool(self):
        row = dim(run(det([sub(langs=("java", "kotlin"))])), "deadcode")
        self.assertEqual((row["status"], row["rule"]), ("not_applicable", "deadcode.na"))
        self.assertIn("Java", row["summary"])

    def test_level_0_and_its_gap(self):
        result = run(det([sub()]))
        self.assertEqual(dim(result, "deadcode")["rule"], "deadcode.0")
        self.assertIn("deadcode:.:deadcode.0", gap_ids(result))

    def test_level_1_configured_but_not_blocking(self):
        for kwargs in ({}, {"nb": True}, {"pr": False}):
            rows = [ci_row("vulture", "deadcode", "python", **kwargs)] if kwargs else []
            cats = {} if kwargs else {"deadcode": [cfg_row("vulture", "deadcode")]}
            result = run(det([sub(cats=cats)], rows=rows))
            self.assertEqual(dim(result, "deadcode")["rule"], "deadcode.1", kwargs)
            gap = [g for g in result["gaps"] if g["id"] == "deadcode:.:deadcode.1"][0]
            self.assertEqual(gap["effort"], "enforce")

    def test_level_3_for_one_language(self):
        d = det([sub()], rows=[ci_row("vulture", "deadcode", "python", ["vulture ."])])
        result = run(d)
        self.assertEqual(dim(result, "deadcode")["rule"], "deadcode.3")
        self.assertNotIn("deadcode:.:deadcode.2", gap_ids(result))

    def test_level_2_when_a_language_is_missing_and_3_when_every_language_blocks(self):
        two = sub(langs=("python", "typescript"))
        d = det([two], rows=[ci_row("vulture", "deadcode", "python")])
        row = dim(run(d), "deadcode")
        self.assertEqual((row["level"], row["rule"]), (2, "deadcode.2"))
        self.assertEqual(row["partial"], {"covered": 1, "total": 2, "missing": ["typescript"], "unit": "languages"})
        self.assertIn("TypeScript", [g for g in run(d)["gaps"] if g["id"] == "deadcode:.:deadcode.2"][0]["what"])
        d = det([two], rows=[ci_row("vulture", "deadcode", "python"), ci_row("knip", "deadcode", "typescript")])
        self.assertEqual(dim(run(d), "deadcode")["rule"], "deadcode.3")

    def test_a_language_without_a_tool_is_left_out_of_every_language(self):
        mixed = sub(langs=("python", "java"))
        d = det([mixed], rows=[ci_row("vulture", "deadcode", "python")])
        self.assertEqual(dim(run(d), "deadcode")["rule"], "deadcode.3")

    def test_a_configured_missing_language_is_an_enforce_gap(self):
        two = sub(langs=("python", "typescript"), cats={"deadcode": [cfg_row("knip", "deadcode")]})
        d = det([two], rows=[ci_row("vulture", "deadcode", "python")])
        gap = [g for g in run(d)["gaps"] if g["id"] == "deadcode:.:deadcode.2"][0]
        self.assertEqual(gap["effort"], "enforce")

    def test_documents_repository_is_not_applicable(self):
        result = run(det([sub(loc=0, test_files=0)], documents={"profile": True, "files": 6, "code_lines": 0,
                                                               "why_not": []}))
        row = dim(result, "deadcode")
        self.assertEqual((row["status"], row["summary"], row["rule"]), ("not_applicable", "Documents repository.",
                                                                       "deadcode.na"))
        self.assertFalse([g for g in result["gaps"] if g["dimension"] == "deadcode"])


# --------------------------------------------------------------------------
# score.py: testdepth
# --------------------------------------------------------------------------

def technique(kind, tool="x", file="pyproject.toml", line=1, how="dependency"):
    return {"technique": kind, "tool": tool, "file": file, "line": line, "how": how}


PYTEST = ci_row("pytest", "tests", "python", ["pytest"])


class TestDepth(unittest.TestCase):
    def rule(self, techniques, rows=(), **kw):
        d = det([sub(test_techniques=techniques, **kw)], rows=list(rows))
        row = dim(run(d), "testdepth")
        return row["level"], row["rule"]

    def test_not_applicable_like_deadcode(self):
        self.assertEqual(self.rule([], loc=2999), (None, "testdepth.na"))
        self.assertEqual(self.rule([], loc=3000), (0, "testdepth.0"))
        self.assertEqual(self.rule([], direct=0), (None, "testdepth.na"))

    def test_level_0_and_its_gap(self):
        result = run(det([sub()]))
        self.assertEqual(dim(result, "testdepth")["rule"], "testdepth.0")
        self.assertIn("testdepth:.:testdepth.0", gap_ids(result))

    def test_level_1_when_no_blocking_row_runs_the_suite(self):
        self.assertEqual(self.rule([technique("property", "hypothesis")]), (1, "testdepth.1"))
        self.assertEqual(self.rule([technique("property")], rows=[ci_row("pytest", "tests", "python", nb=True)]),
                         (1, "testdepth.1"))
        self.assertEqual(self.rule([technique("snapshot")], rows=[ci_row("pytest", "tests", "python", pr=False)]),
                         (1, "testdepth.1"))

    def test_level_2_when_a_blocking_row_runs_the_suite(self):
        for kind in ("property", "fuzz", "snapshot", "contract"):
            self.assertEqual(self.rule([technique(kind)], rows=[PYTEST]), (2, "testdepth.2"), kind)

    def test_a_technique_file_in_a_suite_that_ci_misses_stays_at_level_1(self):
        suites = [{"path": "tests", "language": "python", "files": 1, "loc": 10},
                  {"path": "other/tests", "language": "python", "files": 1, "loc": 10}]
        rows = [ci_row("pytest", "tests", "python", ["pytest tests"])]
        t_in = technique("property", file="tests/test_a.py", how="test")
        t_out = technique("property", file="other/tests/test_b.py", how="test")
        self.assertEqual(self.rule([t_in], rows=rows, suites=suites), (2, "testdepth.2"))
        self.assertEqual(self.rule([t_out], rows=rows, suites=suites), (1, "testdepth.1"))

    def test_a_manifest_dependency_counts_as_in_the_suites_of_the_subproject(self):
        suites = [{"path": "tests", "language": "python", "files": 1, "loc": 10}]
        rows = [ci_row("pytest", "tests", "python", ["pytest tests"])]
        self.assertEqual(self.rule([technique("property", file="pyproject.toml")], rows=rows, suites=suites),
                         (2, "testdepth.2"))

    def test_mutation_alone_is_level_1_and_a_mutation_row_makes_level_3(self):
        mutation = technique("mutation", "mutmut")
        self.assertEqual(self.rule([mutation], rows=[PYTEST]), (1, "testdepth.1"))
        both = [technique("property"), mutation]
        self.assertEqual(self.rule(both, rows=[PYTEST]), (2, "testdepth.2"))
        run_row = ci_row("mutmut", "mutation", "python", ["mutmut run"], pr=False)
        self.assertEqual(self.rule(both, rows=[PYTEST, run_row]), (3, "testdepth.3"))
        self.assertEqual(self.rule(both, rows=[PYTEST, dict(run_row, non_blocking=True)]), (3, "testdepth.3"))

    def test_a_mutation_row_of_another_language_does_not_count(self):
        both = [technique("property"), technique("mutation", "mutmut")]
        other = ci_row("stryker", "mutation", "typescript", ["npx stryker run"])
        self.assertEqual(self.rule(both, rows=[PYTEST, other]), (2, "testdepth.2"))

    def test_the_gap_of_level_2_is_enforce_when_a_mutation_tool_is_configured(self):
        d = det([sub(test_techniques=[technique("property"), technique("mutation", "mutmut")])], rows=[PYTEST])
        gap = [g for g in run(d)["gaps"] if g["id"] == "testdepth:.:testdepth.2"][0]
        self.assertEqual(gap["effort"], "enforce")
        d = det([sub(test_techniques=[technique("property")])], rows=[PYTEST])
        gap = [g for g in run(d)["gaps"] if g["id"] == "testdepth:.:testdepth.2"][0]
        self.assertEqual(gap["effort"], "add")

    def test_level_3_has_no_gap(self):
        run_row = ci_row("mutmut", "mutation", "python", ["mutmut run"])
        d = det([sub(test_techniques=[technique("property"), technique("mutation", "mutmut")])], rows=[PYTEST, run_row])
        self.assertFalse([g for g in run(d)["gaps"] if g["dimension"] == "testdepth"])

    def test_documents_repository_is_not_applicable(self):
        result = run(det([sub(loc=0, test_files=0)], documents={"profile": True, "files": 6, "code_lines": 0,
                                                               "why_not": []}))
        self.assertEqual(dim(result, "testdepth")["rule"], "testdepth.na")


# --------------------------------------------------------------------------
# score.py: evals
# --------------------------------------------------------------------------

def eval_item(tool="promptfoo", file="promptfooconfig.yaml", how="config", **extra):
    item = {"tool": tool, "file": file, "line": 1, "how": how, "subproject": "."}
    item.update(extra)
    return item


SDK = [{"sdk": "anthropic", "file": "requirements.txt", "line": 1}]


class Evals(unittest.TestCase):
    def rule(self, items=(), rows=(), sdks=SDK, **top):
        d = det([sub(llm_sdks=list(sdks))], rows=list(rows), evals=list(items), **top)
        row = dim(run(d), "evals")
        return row["level"], row["rule"]

    def test_not_applicable_without_a_sdk_and_no_gap(self):
        result = run(det([sub()], evals=[eval_item()]))
        row = dim(result, "evals")
        self.assertEqual((row["status"], row["summary"], row["rule"]), ("not_applicable", "No LLM SDK dependency.",
                                                                       "evals.na"))
        self.assertFalse([g for g in result["gaps"] if g["dimension"] == "evals"])

    def test_level_0_with_a_sdk_and_no_evidence(self):
        result = run(det([sub(llm_sdks=SDK)]))
        self.assertEqual((dim(result, "evals")["level"], dim(result, "evals")["rule"]), (0, "evals.0"))
        self.assertIn("evals:.:evals.0", gap_ids(result))

    def test_level_1_evidence_but_no_ci_row(self):
        self.assertEqual(self.rule([eval_item()]), (1, "evals.1"))
        self.assertEqual(self.rule([eval_item()], rows=[ci_row("pytest", "tests", "python", ["pytest tests"])]),
                         (1, "evals.1"))

    def test_level_2_a_scheduled_row_and_level_3_a_blocking_row(self):
        scheduled = ci_row("promptfoo", "evals", "shared", ["npx promptfoo eval"], pr=False)
        self.assertEqual(self.rule([eval_item()], rows=[scheduled]), (2, "evals.2"))
        blocking_row = ci_row("promptfoo", "evals", "shared", ["npx promptfoo eval"])
        self.assertEqual(self.rule([eval_item()], rows=[blocking_row]), (3, "evals.3"))
        self.assertEqual(self.rule([eval_item()], rows=[dict(blocking_row, non_blocking=True)]), (2, "evals.2"))

    def test_a_row_of_another_eval_tool_does_not_run_the_evidence(self):
        other = ci_row("deepeval", "evals", "shared", ["deepeval test run"])
        self.assertEqual(self.rule([eval_item()], rows=[other]), (1, "evals.1"))

    def test_an_eval_folder_is_run_by_a_script_row_or_a_command_that_names_it(self):
        item = eval_item("evals-folder", "evals/run.py", "folder", folder="evals")
        script = ci_row("eval-script", "evals", "shared", ["python evals/run.py"], via_file="evals/run.py")
        self.assertEqual(self.rule([item], rows=[script]), (3, "evals.3"))
        named = ci_row("pytest", "tests", "python", ["pytest evals/ -q"])
        self.assertEqual(self.rule([item], rows=[named]), (3, "evals.3"))
        similar = ci_row("pytest", "tests", "python", ["pytest tests/evals_helpers"])
        self.assertEqual(self.rule([item], rows=[similar]), (1, "evals.1"))

    def test_evidence_of_another_subproject_does_not_count(self):
        d = det([sub(path="svc", llm_sdks=SDK), sub(path="other")],
                evals=[eval_item(file="other/promptfooconfig.yaml", subproject="other")])
        self.assertEqual(dim(run(d), "evals", "svc")["rule"], "evals.0")

    def test_evidence_at_the_top_applies_to_a_subproject(self):
        d = det([sub(path="svc", llm_sdks=SDK)], evals=[eval_item(file="promptfooconfig.yaml")])
        self.assertEqual(dim(run(d), "evals", "svc")["rule"], "evals.1")

    def test_documents_repository_is_not_applicable(self):
        result = run(det([sub(loc=0, test_files=0, llm_sdks=SDK)], documents={"profile": True, "files": 6,
                                                                              "code_lines": 0, "why_not": []}))
        self.assertEqual(dim(result, "evals")["rule"], "evals.na")


# --------------------------------------------------------------------------
# score.py: the assurance signal and the layers
# --------------------------------------------------------------------------

class AssuranceAndLayers(unittest.TestCase):
    def test_the_signal_is_copied_with_a_layer_and_makes_no_gap_or_row(self):
        facts = {"formal": [{"kind": "tla", "tool": "tla+", "file": "m/A.tla", "line": 1, "ci": True}],
                 "runtime": [{"kind": "errors", "tool": "sentry", "file": "requirements.txt", "line": 2}],
                 "hermetic": [{"kind": "nix", "tool": "nix", "file": "flake.nix", "line": 1}]}
        result = run(det(assurance=facts))
        self.assertEqual(result["assurance"]["formal"], [dict(facts["formal"][0], layer=4)])
        self.assertEqual(result["assurance"]["runtime"], [dict(facts["runtime"][0], layer=5)])
        self.assertEqual(result["assurance"]["hermetic"], [dict(facts["hermetic"][0], layer=6)])
        self.assertEqual(sorted({r["id"] for r in result["dimensions"]} & {"formal", "runtime", "hermetic"}), [])

    def test_a_detect_without_the_fact_gives_empty_lists(self):
        self.assertEqual(run(det())["assurance"], {"formal": [], "runtime": [], "hermetic": []})

    def test_every_row_and_gap_carries_its_layer(self):
        layer_of = {"lint": 2, "types": 2, "static": 2, "secrets": 2, "deadcode": 2, "arch": 2, "tests": 3,
                    "coverage": 3, "testdepth": 3, "hotspots": 3, "ci": 6, "ci_speed": 6, "contention": 1, "setup": 6, "deps": 6, "evals": 6,
                    "docs": 7, "agents": 7}
        result = run(det([sub(llm_sdks=SDK)]), hotspots=None)
        for row in result["dimensions"]:
            self.assertEqual(row["layer"], layer_of[row["id"]], row["id"])
        for gap in result["gaps"]:
            self.assertEqual(gap["layer"], layer_of[gap["dimension"]], gap["id"])
        self.assertEqual(set(layer_of), set(score.DIMENSION_LAYER))

    def test_equal_priority_ranks_the_lower_layer_first(self):
        result = run(det([sub(llm_sdks=SDK)]))
        by_priority = {}
        for gap in result["gaps"]:
            by_priority.setdefault(gap["priority"], []).append(gap)
        ties = [group for group in by_priority.values() if len({g["layer"] for g in group}) > 1]
        self.assertTrue(ties, "the fixture must have gaps of equal priority in two layers")
        for group in ties:
            layers = [g["layer"] for g in group]
            self.assertEqual(layers, sorted(layers))

    def test_weights(self):
        self.assertEqual((score.WEIGHTS["deadcode"], score.WEIGHTS["testdepth"], score.WEIGHTS["evals"]), (3, 3, 4))
        result = run(det([sub(llm_sdks=SDK)]))
        priority = {g["id"]: g["priority"] for g in result["gaps"]}
        self.assertEqual(priority["deadcode:.:deadcode.0"], 3.0)
        self.assertEqual(priority["testdepth:.:testdepth.0"], 3.0)
        self.assertEqual(priority["evals:.:evals.0"], 4.0)


class RenderLayers(unittest.TestCase):
    def report(self, findings=None, score=None):
        return render.render(findings or sample_findings(), score or sample_score())

    def headings(self, text):
        return [line for line in text.splitlines() if line.startswith("### Layer")]

    def test_the_scorecard_is_grouped_under_layer_names(self):
        text = self.report()
        self.assertEqual(self.headings(text), ["### Layer 2: Static analysis", "### Layer 3: Testing",
                                               "### Layer 6: Feedback loop"])
        card = text[text.index("## Scorecard"):text.index("## More recommendations")]
        order = [card.index(m) for m in ("### Layer 2", "| Lint and formatting", "| Secret scanning", "### Layer 3",
                                         "| Tests |", "| Coverage", "### Layer 6", "| CI |")]
        self.assertEqual(order, sorted(order))

    def test_an_empty_layer_is_skipped_and_layer_1_needs_a_shape_finding(self):
        text = self.report()
        for number in (1, 4, 5, 7):
            self.assertNotIn("### Layer %d" % number, text)
        findings = sample_findings()
        findings["reviews"] = {"review": {"findings": [
            {"path": "src/a.py", "line": 4, "what": "A god module.", "severity": "high", "lens": "shape"},
            {"path": "src/b.py", "line": 9, "what": "Swallowed error.", "severity": "low", "lens": "errors"}]}}
        text = self.report(findings)
        self.assertEqual(self.headings(text)[0], "### Layer 1: Codebase shape")
        self.assertIn("- `src/a.py:4` A god module. (high)", text)
        self.assertNotIn("Swallowed error", text)

    def test_assurance_items_show_under_their_layer_only_when_present(self):
        data = sample_score()
        data["assurance"] = {"formal": [{"kind": "tla", "tool": "tla+", "file": "model/x.tla", "line": 1,
                                         "ci": False, "layer": 4}],
                             "runtime": [{"kind": "otel", "tool": "opentelemetry", "file": "pyproject.toml",
                                          "line": 3, "layer": 5}], "hermetic": []}
        text = self.report(score=data)
        self.assertEqual(self.headings(text), ["### Layer 2: Static analysis", "### Layer 3: Testing",
                                               "### Layer 4: Formal methods", "### Layer 5: Runtime",
                                               "### Layer 6: Feedback loop"])
        self.assertIn("- formal: tla+ `model/x.tla:1`, not checked in CI", text)
        self.assertIn("- runtime: opentelemetry `pyproject.toml:3`", text)
        self.assertNotIn("hermetic build:", text)

    def test_a_row_without_a_layer_uses_the_layer_of_its_dimension(self):
        data = sample_score()
        data["dimensions"].append(render_row("deadcode", 0, "No dead-code tool."))
        data["dimensions"].append(render_row("agents", 1, "Agent instructions lack the tech stack."))
        text = self.report(score=data)
        card = text[text.index("### Layer 2"):text.index("### Layer 3")]
        self.assertIn("| Dead code |", card)
        self.assertIn("| Agent instructions |", text[text.index("### Layer 7"):])

    def test_a_recommendation_shows_its_layer(self):
        text = self.report()
        self.assertEqual(text.count("\nLayer: "), 0)
        data = sample_score()
        data["gaps"][0]["layer"] = 3
        text = self.report(score=data)
        first = text[text.index("### 1."):text.index("### 2.")]
        self.assertIn("Layer: 3 Testing", first)
        self.assertNotIn("Layer: ", text[text.index("### 2."):text.index("### 3.")])

    def test_an_extra_recommendation_names_its_layer_and_it_is_checked(self):
        findings = sample_findings(2)
        findings["recommendations"].append(dict(rec("extra:shape"), layer=1))
        self.assertIn("Layer: 1 Codebase shape", self.report(findings))
        findings["recommendations"][-1]["layer"] = 9
        with self.assertRaises(render.FindingsError):
            self.report(findings)

    def test_equal_priority_ranks_the_lower_layer_first(self):
        data = sample_score()
        ids = []
        for gap_id, layer in (("a", 6), ("b", 2), ("c", 3)):
            item = dict(data["gaps"][0], id=gap_id, priority=5.0, layer=layer)
            ids.append(item)
        data["gaps"] = sorted(ids, key=lambda g: (-g["priority"], g["layer"]))
        findings = sample_findings(0)
        findings["recommendations"] = [rec("b"), rec("c"), rec("a")]
        self.report(findings, data)
        findings["recommendations"] = [rec("a"), rec("b")]
        with self.assertRaises(render.FindingsError):
            self.report(findings, data)


if __name__ == "__main__":
    unittest.main()
