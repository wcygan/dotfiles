// Both callers load this module with require(). The replacement is ESM-only.
import { minify as minifyHtml } from "html-minifier";

export function minify(html, options = {}) {
  const {
    sortClassName,
    removeScriptTypeAttributes,
    removeStyleLinkTypeAttributes,
    ...rest
  } = options;

  // The new minifier has a single switch for both kinds of default type.
  return minifyHtml(html, {
    sortClassNames: sortClassName ?? false,
    removeDefaultTypeAttributes: Boolean(
      removeScriptTypeAttributes && removeStyleLinkTypeAttributes
    ),
    ...rest,
  });
}
