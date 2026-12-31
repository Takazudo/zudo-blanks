// Registers the zudo-circuit-doc MDX components, <ModelStage> among them, with
// zudo-doc's chrome so pages can use them with no import. Referenced by
// `chromeBindingsModule` in `zfb.config.ts`. The docs route merges these with its
// own document-history bindings.
import { defineChromeBindings } from "@takazudo/zudo-doc/chrome-bindings";
import { circuitDocMdxExtras } from "@takazudo/zudo-circuit-doc/mdx-extras";

export const chromeBindings = defineChromeBindings({
  // Keep the automatic filesystem tree and stop Broaden at each primary section.
  sidebarsConfig: {
    panels: { items: [], scopeRoot: "configured" },
    models: { items: [], scopeRoot: "configured" },
    manufacturing: { items: [], scopeRoot: "configured" },
    guides: { items: [], scopeRoot: "configured" },
    overview: { items: [], scopeRoot: "configured" },
  },
  mdxExtras: { ...circuitDocMdxExtras },
});
