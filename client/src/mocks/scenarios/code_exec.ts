import type { RequestHandler } from "msw";
import { codeExecGetProblemHandler } from "@/gen/api/handlers/codeExecGetProblemHandler";
import { codeExecGetSubmissionHandler } from "@/gen/api/handlers/codeExecGetSubmissionHandler";
import { codeExecListLanguagesHandler } from "@/gen/api/handlers/codeExecListLanguagesHandler";
import { codeExecRunCodeHandler } from "@/gen/api/handlers/codeExecRunCodeHandler";
import { codeExecSubmitCodeHandler } from "@/gen/api/handlers/codeExecSubmitCodeHandler";
import type { LanguagesResponse } from "@/gen/api/types/LanguagesResponse";
import type { ProblemResponse } from "@/gen/api/types/ProblemResponse";
import type { SubmissionResponse } from "@/gen/api/types/SubmissionResponse";
import { env } from "@/lib/env";

// Deterministic "code_exec" scenario: a two-sum problem, six languages, and a submit that is
// queued first and then resolves on the poll with one failing hidden test.
const baseURL = env.NEXT_PUBLIC_API_BASE_URL;

const PROBLEM_ID = "6b8f1d2e-3c4a-4f5b-8a6c-7d9e0f1a2b3c";
const RUN_ID = "0f7a9c1e-2b3d-4e5f-9a8b-1c2d3e4f5a6b";
const SUBMIT_ID = "3f1c2b7e-8d4a-4e6b-9c1d-5a7e9f0b2c44";

const STATEMENT = [
  "Given an array of integers `nums` and an integer `target`, return the indices of the two",
  "numbers that add up to `target`. Each input has exactly one solution.",
  "",
  "Input: the target on the first line, then the numbers separated by spaces.",
  "Output: the two indices, separated by a space.",
].join("\n");

const PROBLEM: ProblemResponse = {
  difficulty: "easy",
  memory_limit_mb: 256,
  problem_id: PROBLEM_ID,
  samples: [
    { name: "sample_1", stdin: "9\n2 7 11 15\n", expected: "0 1" },
    { name: "sample_2", stdin: "6\n3 2 4\n", expected: "1 2" },
  ],
  slug: "two-sum",
  starter_code: [
    {
      language: "python",
      code: [
        "def solve(nums: list[int], target: int) -> list[int]:",
        "    # TODO: return the indices of the two numbers that add up to target",
        "    return []",
        "",
        "",
        "target = int(input())",
        "nums = list(map(int, input().split()))",
        "print(*solve(nums, target))",
        "",
      ].join("\n"),
    },
    {
      language: "java",
      code: [
        "import java.util.*;",
        "",
        "public class Main {",
        "    static int[] solve(int[] nums, int target) {",
        "        // TODO: return the indices of the two numbers that add up to target",
        "        return new int[0];",
        "    }",
        "",
        "    public static void main(String[] args) {",
        "        Scanner in = new Scanner(System.in);",
        "        int target = in.nextInt();",
        "        List<Integer> list = new ArrayList<>();",
        "        while (in.hasNextInt()) list.add(in.nextInt());",
        "        int[] nums = list.stream().mapToInt(Integer::intValue).toArray();",
        '        System.out.println(Arrays.toString(solve(nums, target)).replaceAll("[\\\\[\\\\],]", ""));',
        "    }",
        "}",
        "",
      ].join("\n"),
    },
    {
      language: "cpp",
      code: [
        "#include <bits/stdc++.h>",
        "using namespace std;",
        "",
        "vector<int> solve(const vector<int>& nums, int target) {",
        "    // TODO: return the indices of the two numbers that add up to target",
        "    return {};",
        "}",
        "",
        "int main() {",
        "    int target;",
        "    cin >> target;",
        "    vector<int> nums;",
        "    int x;",
        "    while (cin >> x) nums.push_back(x);",
        "    vector<int> out = solve(nums, target);",
        "    for (size_t i = 0; i < out.size(); i++) {",
        "        if (i) cout << ' ';",
        "        cout << out[i];",
        "    }",
        "    cout << '\\n';",
        "}",
        "",
      ].join("\n"),
    },
    {
      language: "c",
      code: [
        "#include <stdio.h>",
        "",
        "/* TODO: set out[0] and out[1] to the indices of the two numbers that add up to target. */",
        "static void solve(const int *nums, int n, int target, int out[2]) {",
        "    (void)nums; (void)n; (void)target;",
        "    out[0] = 0;",
        "    out[1] = 0;",
        "}",
        "",
        "int main(void) {",
        "    int target = 0;",
        "    static int nums[10000];",
        "    int n = 0;",
        '    if (scanf("%d", &target) != 1) return 0;',
        '    while (n < 10000 && scanf("%d", &nums[n]) == 1) n++;',
        "    int out[2];",
        "    solve(nums, n, target, out);",
        '    printf("%d %d\\n", out[0], out[1]);',
        "    return 0;",
        "}",
        "",
      ].join("\n"),
    },
    {
      language: "javascript",
      code: [
        'const data = require("fs").readFileSync(0, "utf8").split(/\\s+/).filter(Boolean).map(Number);',
        "const target = data[0];",
        "const nums = data.slice(1);",
        "",
        "function solve(nums, target) {",
        "  // TODO: return the indices of the two numbers that add up to target",
        "  return [];",
        "}",
        "",
        'console.log(solve(nums, target).join(" "));',
        "",
      ].join("\n"),
    },
    {
      language: "go",
      code: [
        "package main",
        "",
        "import (",
        '\t"fmt"',
        '\t"strings"',
        ")",
        "",
        "// solve returns the indices of the two numbers that add up to target.",
        "func solve(nums []int, target int) []int {",
        "\t// TODO: implement",
        "\treturn nil",
        "}",
        "",
        "func main() {",
        "\tvar target int",
        "\tfmt.Scan(&target)",
        "\tnums := []int{}",
        "\tvar x int",
        "\tfor {",
        "\t\tif _, err := fmt.Scan(&x); err != nil {",
        "\t\t\tbreak",
        "\t\t}",
        "\t\tnums = append(nums, x)",
        "\t}",
        "\tout := solve(nums, target)",
        "\tparts := make([]string, len(out))",
        "\tfor i, v := range out {",
        "\t\tparts[i] = fmt.Sprint(v)",
        "\t}",
        '\tfmt.Println(strings.Join(parts, " "))',
        "}",
        "",
      ].join("\n"),
    },
  ],
  statement_md: STATEMENT,
  time_limit_ms: 3000,
  title: "Two Sum",
};

const LANGUAGES: LanguagesResponse = {
  languages: [
    { language: "python", display_name: "Python", version: "3.12" },
    { language: "java", display_name: "Java", version: "21" },
    { language: "cpp", display_name: "C++", version: "g++ 13" },
    { language: "c", display_name: "C", version: "gcc 13" },
    { language: "javascript", display_name: "JavaScript", version: "node 20" },
    { language: "go", display_name: "Go", version: "1.22" },
  ],
};

/** `run` always finishes within the 1.5 s budget in this scenario. */
const RUN_RESULT: SubmissionResponse = {
  submission_id: RUN_ID,
  kind: "run",
  status: "ok",
  passed: 2,
  total: 2,
  tests: [
    { name: "sample_1", verdict: "pass", time_ms: 12 },
    { name: "sample_2", verdict: "pass", time_ms: 11 },
  ],
};

/** `submit` is queued; the first poll of GET /submissions/{id} returns the final result. */
const SUBMIT_QUEUED: SubmissionResponse = {
  submission_id: SUBMIT_ID,
  kind: "submit",
  status: "queued",
};

const SUBMIT_FINAL: SubmissionResponse = {
  submission_id: SUBMIT_ID,
  kind: "submit",
  status: "ok",
  passed: 2,
  total: 3,
  tests: [
    { name: "basic_pair", verdict: "pass", time_ms: 14 },
    { name: "negative_numbers", verdict: "pass", time_ms: 13 },
    { name: "duplicate_values", verdict: "wrong_answer", time_ms: 15 },
  ],
};

export const code_execHandlers: RequestHandler[] = [
  codeExecGetProblemHandler(PROBLEM, { baseURL }),
  codeExecListLanguagesHandler(LANGUAGES, { baseURL }),
  codeExecRunCodeHandler(RUN_RESULT, { baseURL }),
  codeExecSubmitCodeHandler(SUBMIT_QUEUED, { baseURL }),
  codeExecGetSubmissionHandler(SUBMIT_FINAL, { baseURL }),
];
