import { test } from "node:test";
import assert from "node:assert/strict";
import {
  HOST_TOOLCHAIN,
  SUPPORTED_HOSTS,
  createCompatManifest,
} from "../scripts/compat-hosts.mjs";

const original = {
  scripts: { prepack: "build", test: "node --test" },
  devDependencies: {
    "@deepseek-ai/dsh-agent-loop": "baseline",
    "@deepseek-ai/dsh-invariants": "baseline",
    "@deepseek-ai/cordis": "baseline",
    react: "19.3.1",
  },
};

for (const version of SUPPORTED_HOSTS) {
  test(`compat fixture pins the published toolchain for ${version}`, () => {
    const before = structuredClone(original);
    const manifest = createCompatManifest(original, version);
    const deps = manifest.devDependencies;
    const toolchain = HOST_TOOLCHAIN[version];
    assert.equal(deps["@deepseek-ai/cordis"], toolchain.cordis);
    assert.equal(deps["@deepseek-ai/schemastery"], toolchain.schemastery);
    assert.equal(deps["@deepseek-ai/cordis-plugin-loader"], toolchain.loader);
    assert.equal(deps["@deepseek-ai/cordis-plugin-include"], toolchain.include);
    assert.equal(deps["@deepseek-ai/dsh-invariants"], undefined);
    assert.equal(deps["@deepseek-ai/dsh-agent-loop"], version);
    assert.equal(deps.react, original.devDependencies.react);
    assert.equal(manifest.private, true);
    assert.equal(manifest.scripts.prepack, undefined);
    assert.equal(manifest.scripts.test, original.scripts.test);
    assert.deepEqual(original, before);
  });
}

test("compat fixture rejects an unverified host instead of guessing its dependencies", () => {
  assert.throws(
    () => createCompatManifest(original, "0.2.1-rc.2"),
    /Supported test hosts/,
  );
  assert.throws(
    () => createCompatManifest(original, "0.1.7-rc.3"),
    /Supported test hosts/,
  );
});
