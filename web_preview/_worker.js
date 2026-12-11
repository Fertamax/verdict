// Verdict front door: verdict-watch.pages.dev serves the live app
// directly by proxying every request to the origin.
// The origin URL lives in the Cloudflare Pages secret VERDICT_ORIGIN
// and is never written in this repo, so the origin stays private.
// The visitor's address bar stays on verdict-watch.pages.dev.

export default {
  async fetch(request, env) {
    const origin = env && env.VERDICT_ORIGIN;
    if (!origin) {
      return new Response(
        "Verdict origin is not configured right now. Please retry in a moment.",
        { status: 502, headers: { "content-type": "text/plain; charset=utf-8" } }
      );
    }
    const originHost = new URL(origin).host;

    const url = new URL(request.url);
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
      return new Response(
        "Verdict origin is unreachable right now. Please retry in a moment.",
        { status: 502, headers: { "content-type": "text/plain; charset=utf-8" } }
      );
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
