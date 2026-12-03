/**
 * Frontend boundary rules — docs/REPO_STRUCTURE.md §5.1. CI fails on any violation.
 * @type {import('dependency-cruiser').IConfiguration}
 */
module.exports = {
  forbidden: [
    {
      name: "no-circular",
      severity: "error",
      comment: "Cycles are forbidden.",
      from: { pathNot: "^src/gen/" },
      to: { circular: true },
    },
    {
      name: "nothing-imports-app",
      severity: "error",
      comment: "Nothing imports from app/** (routes are leaves).",
      from: { pathNot: "^src/app/" },
      to: { path: "^src/app/" },
    },
    {
      name: "feature-isolation",
      severity: "error",
      comment:
        "features/X may import features/Y only through features/Y/index.ts (its public barrel).",
      from: { path: "^src/features/([^/]+)/" },
      to: {
        path: "^src/features/([^/]+)/",
        pathNot: ["^src/features/$1/", "^src/features/[^/]+/index\\.tsx?$"],
      },
    },
    {
      name: "outside-features-use-barrels",
      severity: "error",
      comment: "app/ and other layers import a feature only through its index.ts barrel.",
      from: { pathNot: ["^src/features/", "^src/mocks/scenarios/"] },
      to: { path: "^src/features/[^/]+/.+", pathNot: "^src/features/[^/]+/index\\.tsx?$" },
    },
    {
      name: "scene-is-store-driven",
      severity: "error",
      comment:
        "scene/** must not import features/** or gen/**; it reads stores only (keeps it XR-reusable).",
      from: { path: "^src/scene/" },
      to: { path: ["^src/features/", "^src/gen/", "^src/app/", "^src/mocks/"] },
    },
    {
      name: "scene-no-network-or-voice",
      severity: "error",
      comment: "scene/** has no network or Pipecat imports (docs/FRONTEND.md §4).",
      from: { path: "^src/scene/" },
      to: { path: ["@pipecat-ai", "@tanstack", "@supabase", "^src/lib/(http|api|supabase)"] },
    },
    {
      name: "gen-only-via-lib-api-or-features",
      severity: "error",
      comment: "gen/** is imported only through lib/api.ts, feature hooks, or mocks.",
      from: {
        pathNot: ["^src/gen/", "^src/lib/api\\.ts$", "^src/features/", "^src/mocks/"],
      },
      to: { path: "^src/gen/" },
    },
    {
      name: "stores-are-leaves",
      severity: "error",
      comment: "stores/** must not import features, scene or components.",
      from: { path: "^src/stores/" },
      to: { path: ["^src/features/", "^src/scene/", "^src/components/"] },
    },
    {
      name: "lib-is-foundation",
      severity: "error",
      comment: "lib/** must not import features, scene, stores or components.",
      from: { path: "^src/lib/" },
      to: { path: ["^src/features/", "^src/scene/", "^src/stores/", "^src/components/"] },
    },
    {
      name: "ui-primitives-are-leaves",
      severity: "error",
      comment: "components/ui (shadcn) imports only lib/ and other ui primitives.",
      from: { path: "^src/components/ui/" },
      to: { path: ["^src/features/", "^src/scene/", "^src/stores/", "^src/gen/"] },
    },
    {
      name: "mocks-not-in-product-code",
      severity: "error",
      comment: "Only test setup and the dev-only Providers bootstrap may import src/mocks.",
      from: {
        path: "^src/",
        pathNot: [
          "^src/mocks/",
          "^src/test/",
          "\\.test\\.tsx?$",
          "^src/components/app/Providers\\.tsx$",
        ],
      },
      to: { path: "^src/mocks/" },
    },
    {
      name: "not-to-unresolvable",
      severity: "error",
      from: {},
      to: { couldNotResolve: true },
    },
  ],
  options: {
    doNotFollow: { path: ["node_modules"] },
    tsPreCompilationDeps: true,
    tsConfig: { fileName: "tsconfig.json" },
    enhancedResolveOptions: {
      exportsFields: ["exports"],
      conditionNames: ["import", "require", "node", "default", "types"],
      extensions: [".ts", ".tsx", ".js", ".mjs", ".cjs", ".json", ".d.ts"],
      mainFields: ["module", "main", "types", "typings"],
    },
    reporterOptions: { text: { highlightFocused: true } },
  },
};
