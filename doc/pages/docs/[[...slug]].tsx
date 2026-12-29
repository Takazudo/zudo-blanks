import type { PageContext, PathsContext, StaticPropsContext } from "@takazudo/zfb/content";
import type { DocPageBaseProps } from "@takazudo/zudo-doc/doc-page-props";
import { routeContext } from "virtual:zudo-doc-route-context";
import {
  getDocPageStaticProps,
  type RouteContextPayload,
} from "@takazudo/zudo-doc/route-context";
import { createChromeLoader } from "@takazudo/zudo-doc/chrome";
import { DocHistoryBoundary as DocHistory } from "@takazudo/zudo-doc/doc-history-area";
import { defineChromeBindings } from "@takazudo/zudo-doc/chrome-bindings";
import { chromeBindings } from "virtual:zudo-doc-chrome-bindings";
import "../lib/_circuit-doc-islands";
import migratedDocHistoryMeta from "../../.zfb/migrated-doc-history-meta.json";

const ctx = routeContext as unknown as RouteContextPayload;
const loadPage = createChromeLoader(ctx, {
  ...chromeBindings,
  ...defineChromeBindings({
    DocHistory,
    // Explicit prior paths supplement Git's rename heuristic for this migration.
    // Native chrome renders the metadata; unaffected pages keep package values.
    docHistoryMeta: {
      ...chromeBindings.docHistoryMeta,
      ...migratedDocHistoryMeta,
    },
  }),
});

export const frontmatter = { title: "Docs" };

export async function paths({ content }: PathsContext) {
  const { routeCtx } = await loadPage(content);
  const locale = routeCtx.defaultLocale;
  const source = routeCtx.resolveNavSource(locale, undefined);
  return routeCtx.buildDocRouteEntries({
    source,
    locale,
    routeSig: `docs;${locale}`,
  }).map((item) => ({
    params: { slug: item.slugParams },
    props: item.props,
  }));
}

export const getStaticProps = (context: StaticPropsContext) =>
  getDocPageStaticProps(context, ctx.settings);

export default async function DocsPage(
  props: DocPageBaseProps,
  { content }: PageContext,
) {
  const { routeCtx, chrome } = await loadPage(content);
  return chrome.renderDocPage(props, {
    locale: routeCtx.defaultLocale,
    docHistoryContentDir: routeCtx.settings.docsDir,
  });
}
