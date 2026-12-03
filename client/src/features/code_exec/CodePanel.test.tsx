import { act, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { HttpResponse, http } from "msw";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { server } from "@/mocks/node";
import { useEditorStore } from "@/stores/editorStore";
import { renderWithQuery } from "@/test/render";
import { CodePanel } from "./CodePanel";

// Monaco does not load in jsdom; the wrapper is replaced by a plain text area.
vi.mock("./CodeEditor", async () => {
  const React = await import("react");
  return {
    CodeEditor: (props: {
      label: string;
      language: string;
      value: string;
      onChange: (value: string) => void;
      onFocusChange: (focused: boolean) => void;
    }) =>
      React.createElement("textarea", {
        "aria-label": props.label,
        "data-language": props.language,
        value: props.value,
        onChange: (event: { target: { value: string } }) => props.onChange(event.target.value),
        onFocus: () => props.onFocusChange(true),
        onBlur: () => props.onFocusChange(false),
      }),
  };
});

const API = "http://api.test";
const SUBMIT_ID = "3f1c2b7e-8d4a-4e6b-9c1d-5a7e9f0b2c44";

const editor = () => screen.getByRole("textbox", { name: /code editor/i });
const editorText = () => (editor() as HTMLTextAreaElement).value;
const languageSelect = () => screen.getByRole("combobox", { name: "Language" });

function renderPanel() {
  act(() => useEditorStore.getState().openProblem("p1"));
  const view = renderWithQuery(<CodePanel sessionId="s1" />);
  return view;
}

async function waitForProblem() {
  return screen.findByRole("heading", { name: "Two Sum" });
}

beforeEach(() => {
  useEditorStore.getState().reset();
});

afterEach(() => {
  server.events.removeAllListeners();
});

describe("CodePanel", () => {
  it("FR-CODE-1: renders nothing until the store opens it, and closes from the close control", async () => {
    const user = userEvent.setup();
    const view = renderWithQuery(<CodePanel sessionId="s1" />);
    expect(view.container).toBeEmptyDOMElement();

    act(() => useEditorStore.getState().openProblem("p1"));
    await waitForProblem();
    expect(useEditorStore.getState().open).toBe(true);

    await user.click(screen.getByRole("button", { name: "Close code panel" }));
    expect(useEditorStore.getState().open).toBe(false);
    expect(view.container).toBeEmptyDOMElement();
  });

  it("FR-CODE-2: lists the six languages and keeps each language's draft when switching", async () => {
    const user = userEvent.setup();
    renderPanel();
    await waitForProblem();

    const names = within(languageSelect())
      .getAllByRole("option")
      .map((option) => option.textContent);
    expect(names).toEqual(["Python", "Java", "C++", "C", "JavaScript", "Go"]);

    expect(editorText()).toContain("def solve");
    await user.type(editor(), "\n# my python draft");

    await user.selectOptions(languageSelect(), "java");
    expect(editorText()).toContain("class Main");
    expect(editorText()).not.toContain("my python draft");

    await user.selectOptions(languageSelect(), "python");
    expect(editorText()).toContain("# my python draft");
  });

  it("FR-CODE-2: drafts survive closing and reopening the panel", async () => {
    const user = userEvent.setup();
    renderPanel();
    await waitForProblem();
    await user.type(editor(), "\n# kept");

    await user.click(screen.getByRole("button", { name: "Close code panel" }));
    act(() => useEditorStore.getState().openProblem("p1"));

    await waitForProblem();
    expect(editorText()).toContain("# kept");
  });

  it("FR-CODE-3: Run posts to /code/run and renders visible sample results", async () => {
    const user = userEvent.setup();
    const urls: string[] = [];
    server.events.on("request:start", ({ request }) => urls.push(request.url));
    renderPanel();
    await waitForProblem();

    await user.click(screen.getByRole("button", { name: /run samples/i }));

    expect(await screen.findByText("2/2 passed")).toBeInTheDocument();
    expect(screen.getByText("All tests passed")).toBeInTheDocument();
    expect(urls.some((url) => url === `${API}/api/v1/sessions/s1/code/run`)).toBe(true);
    expect(urls.some((url) => url.endsWith("/code/submit"))).toBe(false);
  });

  it("FR-CODE-3: Submit posts to /code/submit and lists failing hidden tests", async () => {
    const user = userEvent.setup();
    const urls: string[] = [];
    server.events.on("request:start", ({ request }) => urls.push(request.url));
    renderPanel();
    await waitForProblem();

    await user.click(screen.getByRole("button", { name: "Submit" }));

    const failing = await screen.findByRole("list", { name: "Failing tests" }, { timeout: 4000 });
    expect(within(failing).getByText("duplicate_values")).toBeInTheDocument();
    expect(within(failing).getByText("wrong answer")).toBeInTheDocument();
    expect(screen.getByText("2/3 passed")).toBeInTheDocument();
    expect(screen.getByText("Some tests failed")).toBeInTheDocument();
    expect(urls.some((url) => url === `${API}/api/v1/sessions/s1/code/submit`)).toBe(true);
  });

  it("FR-CODE-3: a rejected run shows the server detail in an inline alert", async () => {
    const user = userEvent.setup();
    server.use(
      http.post(`${API}/api/v1/sessions/:session_id/code/run`, () =>
        HttpResponse.json(
          { title: "Too many runs", code: "rate_limited", detail: "Wait 2 seconds." },
          { status: 429, headers: { "Content-Type": "application/problem+json" } },
        ),
      ),
    );
    renderPanel();
    await waitForProblem();

    await user.click(screen.getByRole("button", { name: /run samples/i }));

    expect(await screen.findByText(/wait 2 seconds/i)).toBeInTheDocument();
  });

  it("FR-CODE-5: a queued submission polls until final and never locks the editor", async () => {
    const user = userEvent.setup();
    let polls = 0;
    server.use(
      http.get(`${API}/api/v1/submissions/:submission_id`, ({ params }) => {
        polls += 1;
        if (polls === 1) {
          return HttpResponse.json({
            submission_id: params.submission_id,
            kind: "submit",
            status: "running",
          });
        }
        return HttpResponse.json({
          submission_id: params.submission_id,
          kind: "submit",
          status: "ok",
          passed: 3,
          total: 3,
          tests: [{ name: "basic_pair", verdict: "pass" }],
        });
      }),
    );
    renderPanel();
    await waitForProblem();

    await user.click(screen.getByRole("button", { name: "Submit" }));

    expect(await screen.findByText(/evaluating your code/i)).toBeInTheDocument();
    expect(editor()).toBeEnabled();
    await user.type(editor(), "\n# still typing");
    expect(editorText()).toContain("# still typing");

    expect(await screen.findByText("3/3 passed", undefined, { timeout: 4000 })).toBeInTheDocument();
    expect(screen.queryByText(/evaluating your code/i)).not.toBeInTheDocument();
    expect(polls).toBeGreaterThanOrEqual(2);
  });

  it("FR-CODE-5: an RTVI code.result for the pending submission ends evaluation without waiting for the poll", async () => {
    const user = userEvent.setup();
    server.use(
      http.get(`${API}/api/v1/submissions/:submission_id`, ({ params }) =>
        HttpResponse.json({
          submission_id: params.submission_id,
          kind: "submit",
          status: "running",
        }),
      ),
    );
    renderPanel();
    await waitForProblem();

    await user.click(screen.getByRole("button", { name: "Submit" }));
    expect(await screen.findByText(/evaluating your code/i)).toBeInTheDocument();

    // A result for some other submission must not end this one.
    act(() =>
      useEditorStore.getState().setResult({
        type: "code.result",
        submission_id: "00000000-0000-4000-8000-000000000000",
        kind: "submit",
        passed: 0,
        total: 3,
        failing: [],
        status: "ok",
        ts_ms: 1,
      }),
    );
    expect(screen.getByText(/evaluating your code/i)).toBeInTheDocument();

    act(() =>
      useEditorStore.getState().setResult({
        type: "code.result",
        submission_id: SUBMIT_ID,
        kind: "submit",
        passed: 1,
        total: 3,
        failing: ["duplicate_values"],
        status: "ok",
        ts_ms: 2,
      }),
    );

    await waitFor(() => expect(screen.getByText("1/3 passed")).toBeInTheDocument());
    expect(screen.getByRole("list", { name: "Failing tests" })).toHaveTextContent(
      "duplicate_values",
    );
    expect(screen.queryByText(/evaluating your code/i)).not.toBeInTheDocument();
  });

  it("FR-CODE-1: editor focus and blur update editorStore.focused, and closing clears it", async () => {
    const user = userEvent.setup();
    renderPanel();
    await waitForProblem();

    await user.click(editor());
    expect(useEditorStore.getState().focused).toBe(true);

    await user.tab();
    expect(useEditorStore.getState().focused).toBe(false);

    await user.click(editor());
    expect(useEditorStore.getState().focused).toBe(true);

    await user.click(screen.getByRole("button", { name: "Close code panel" }));
    expect(useEditorStore.getState().focused).toBe(false);
  });
});
