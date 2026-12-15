// Exact published host/toolchain combinations; never infer a host from a range.
//
// The carrier's supported floor moved to DSH 0.3.0-rc.2: Session data lives on
// `ctx.sessionData`, the store owns Session entry/announcement, tool registries
// are explicit roots, and the subagent service no longer lists children. The
// plugin's engines.dsh and peer ranges name only this host line, so the matrix
// verifies exactly one toolchain instead of replaying retired ones.
export const SUPPORTED_HOSTS = ["0.3.0-rc.2"];

/** The published dependency pins each supported host was verified against. */
export const HOST_TOOLCHAIN = {
  "0.3.0-rc.2": {
    cordis: "4.2.0",
    schemastery: "3.20.0",
    include: "~1.2.0",
    loader: "~1.2.0",
  },
};

export function createCompatManifest(original, version) {
  const toolchain = HOST_TOOLCHAIN[version];
  if (toolchain === undefined) {
    throw new Error(`Supported test hosts: ${SUPPORTED_HOSTS.join(", ")}`);
  }
  const manifest = structuredClone(original);
  manifest.private = true;
  delete manifest.scripts.prepack;
  delete manifest.devDependencies["@deepseek-ai/dsh-invariants"];
  for (const name of Object.keys(manifest.devDependencies)) {
    if (name.startsWith("@deepseek-ai/dsh-")) manifest.devDependencies[name] = version;
  }
  Object.assign(manifest.devDependencies, {
    "@deepseek-ai/cordis": toolchain.cordis,
    "@deepseek-ai/schemastery": toolchain.schemastery,
    "@deepseek-ai/cordis-plugin-include": toolchain.include,
    "@deepseek-ai/cordis-plugin-loader": toolchain.loader,
  });
  return manifest;
}
