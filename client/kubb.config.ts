import { adapterOas } from "@kubb/adapter-oas";
import { pluginClient } from "@kubb/plugin-client";
import { pluginFaker } from "@kubb/plugin-faker";
import { pluginMsw } from "@kubb/plugin-msw";
import { pluginReactQuery } from "@kubb/plugin-react-query";
import { pluginTs } from "@kubb/plugin-ts";
import { pluginZod } from "@kubb/plugin-zod";
import { defineConfig } from "kubb/config";

// Input is the committed contract pulled from the backend branch (docs/API.md §4).
export default defineConfig({
  input: process.env.OPENAPI_PATH ?? "../server/openapi.json",
  output: { path: "./src/gen/api", clean: true },
  adapter: adapterOas({ integerType: "number" }),
  plugins: [
    pluginTs(),
    pluginZod(),
    pluginClient({ importPath: "@/lib/http" }),
    pluginReactQuery({ hooks: true }),
    pluginFaker({ seed: 42 }),
    pluginMsw({ handlers: true, parser: "faker" }),
  ],
});
