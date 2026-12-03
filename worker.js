// バスケまとめ：静的ファイルに無いURLだけ、ここに来る（ふつうのページは素通り）。
// 「/」→ index.html を出す。「/about」のような .html なしは「/about.html」へ301で転送する。
// 「/calendar/」のようなフォルダは、その中の index.html があれば出す。「/calendar」は「/calendar/」へ301（GitHub Pages と同じ）。
// 本番の住所（basuke-matome.jp）以外（試験用の workers.dev など）は、ここで作る応答にも noindex をつける。
// 静的ファイルの応答は _headers でつける（ここを通らないため）。
const PRODUCTION_HOSTS = new Set(["basuke-matome.jp", "www.basuke-matome.jp"]);

function finish(response, url) {
  if (PRODUCTION_HOSTS.has(url.hostname)) return response;
  const marked = new Response(response.body, response);
  marked.headers.set("X-Robots-Tag", "noindex");
  return marked;
}

async function route(request, env, url) {
  if (url.pathname.endsWith("/")) {
    const index = new URL(url);
    index.pathname = url.pathname + "index.html";
    const res = await env.ASSETS.fetch(new Request(index, request));
    if (res.ok || url.pathname === "/") return res;
  }
  if (!url.pathname.endsWith("/") && !url.pathname.split("/").pop().includes(".")) {
    const target = new URL(url);
    target.pathname = url.pathname + ".html";
    const head = await env.ASSETS.fetch(new Request(target, { method: "HEAD" }));
    if (head.ok) return Response.redirect(target.toString(), 301);
    const folder = new URL(url);
    folder.pathname = url.pathname + "/index.html";
    const dir = await env.ASSETS.fetch(new Request(folder, { method: "HEAD" }));
    if (dir.ok) {
      const slash = new URL(url);
      slash.pathname = url.pathname + "/";
      return Response.redirect(slash.toString(), 301);
    }
  }
  return new Response("Not Found", { status: 404, headers: { "content-type": "text/plain; charset=utf-8" } });
}

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    return finish(await route(request, env, url), url);
  },
};
