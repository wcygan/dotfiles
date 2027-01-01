import assert from "node:assert/strict";
import { createRequire } from "node:module";
import test from "node:test";

const require = createRequire(import.meta.url);

test("Docusaurus and webpack both use the patched HTML minifier", async () => {
  for (const caller of ["@docusaurus/bundler", "html-webpack-plugin"]) {
    const load = createRequire(require.resolve(caller));
    assert.equal(
      load.resolve("html-minifier-terser"),
      require.resolve("./html-minifier/index.js"),
      caller,
    );
    const { minify } = load("html-minifier-terser");
    const html = await minify(
      '<style type="text/css"></style><script type="text/javascript"></script>' +
        '<script type="module"></script><pre>A  &lt; B</pre>',
      {
        removeScriptTypeAttributes: true,
        removeStyleLinkTypeAttributes: true,
        sortClassName: false,
      },
    );
    assert.equal(
      html,
      '<style></style><script></script><script type="module"></script><pre>A  &lt; B</pre>',
    );
  }
});

test("Cheerio and the webpack error renderer can still select elements", () => {
  const $ = require("cheerio").load("<ul><li>one</li><li>two</li></ul>");
  assert.equal($("ul > li").filter(":first").text(), "one");
  const PrettyError = require("pretty-error");
  assert.match(new PrettyError().render(new Error("docs error")), /docs error/);
});
