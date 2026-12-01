import { compile } from "json-schema-to-typescript";
import { readFile, writeFile, mkdir } from "node:fs/promises";

const names = [
  "ScoredEvaluation",
  "WhatIfInput",
  "ChallengeInput",
  "DiscoveryResult",
  "ApprovalInput",
  "ClarificationInput",
  "ProfileInput",
  "Profile",
  "Verdict",
  "RunEvent",
  "RunSnapshot",
  "StartRunReply",
];
await mkdir(new URL("./src/generated/", import.meta.url), { recursive: true });
for (const name of names) {
  const schema = JSON.parse(
    await readFile(
      new URL(`../../schemas/${name}.json`, import.meta.url),
      "utf8",
    ),
  );
  const result = await compile(schema, name, {
    bannerComment:
      "/* Generated from the shared Python JSON Schema. Do not edit. */",
  });
  const target = new URL(`./src/generated/${name}.ts`, import.meta.url);
  if (process.argv.includes("--check")) {
    if ((await readFile(target, "utf8")) !== result)
      throw new Error(`Client type drift: ${name}`);
  } else {
    await writeFile(target, result);
  }
}
