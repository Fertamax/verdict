// Verdict front door: verdict-watch.pages.dev serves the live app
// directly by proxying every request to the origin.
// The origin URL lives in the Cloudflare Pages secret VERDICT_ORIGIN
// and is never written in this repo, so the origin stays private.
// The visitor's address bar stays on verdict-watch.pages.dev.

function jsonError(message, upstreamStatus) {
  // Cloudflare replaces the body of a 502 response served from
  // Pages with its own HTML error page (verified live 2026-12-11:
  // origin 502 JSON became a Cloudflare HTML 502 at the edge,
  // while a 404 JSON passed through untouched). The frontend
  // parses every /api/ response as JSON, so an upstream 5xx
  // must reach the browser as JSON. A 200 envelope carrying
  // the real upstream status is the only status Cloudflare
  // never rewrites; the frontend treats any body with an
  // "error" field as a failure, so this behaves exactly like
  // an error response in the UI.
  return new Response(
    JSON.stringify({ error: message, upstream_status: upstreamStatus }),
    { status: 200,
      headers: { "content-type": "application/json; charset=utf-8",
                 "cache-control": "no-store" } }
  );
}

export default {
  async fetch(request, env) {
    const origin = env && env.VERDICT_ORIGIN;
    const url = new URL(request.url);
    const isApi = url.pathname.startsWith("/api/");
    if (!origin) {
      if (isApi) {
        return jsonError(
          "Verdict origin is not configured right now. Please retry in a moment.",
          502);
      }
      return new Response(
        "Verdict origin is not configured right now. Please retry in a moment.",
        { status: 502, headers: { "content-type": "text/plain; charset=utf-8" } }
      );
    }
    const originHost = new URL(origin).host;

    const target = origin + url.pathname + url.search;

    const headers = new Headers(request.headers);
    headers.delete("host");
    headers.set("x-forwarded-host", url.host);
    headers.set("x-forwarded-proto", "https");

    const init = {
      method: request.method,
      headers,
      redirect: "manual",
    };
    if (request.method !== "GET" && request.method !== "HEAD") {
      init.body = request.body;
    }

    let upstream;
    try {
      upstream = await fetch(target, init);
    } catch (err) {
      if (isApi) {
        return jsonError(
          "Verdict origin is unreachable right now. Please retry in a moment.",
          502);
      }
      return new Response(
        "Verdict origin is unreachable right now. Please retry in a moment.",
        { status: 502, headers: { "content-type": "text/plain; charset=utf-8" } }
      );
    }

    // Never let an upstream 5xx reach the browser as a 502:
    // Cloudflare swaps the body for its HTML error page, and
    // the frontend cannot parse HTML as JSON.
    if (isApi && upstream.status >= 500) {
      let message = "Upstream error (HTTP " + upstream.status + ")";
      try {
        const bodyText = await upstream.text();
        const parsed = JSON.parse(bodyText);
        if (parsed && typeof parsed.error === "string" && parsed.error) {
          message = parsed.error;
        }
      } catch (e) {
        // Non-JSON upstream body: keep the generic message.
      }
      return jsonError(message, upstream.status);
    }

    const out = new Headers(upstream.headers);

    // Keep any upstream redirect on this domain, never the origin host.
    const location = out.get("location");
    if (location && location.includes(originHost)) {
      out.set("location", location.replace(origin, url.origin));
    }

    if (url.pathname.startsWith("/api/")) {
      out.set("cache-control", "no-store");
    } else if (/\.(webp|png|jpg|jpeg|svg|ico|js|css|woff2?)$/.test(url.pathname)) {
      out.set("cache-control", "public, max-age=3600");
    } else {
      out.set("cache-control", "no-cache");
    }

    return new Response(upstream.body, {
      status: upstream.status,
      statusText: upstream.statusText,
      headers: out,
    });
  },
};
