interface Env {
  RENDER_API_URL?: string;
}

interface PagesContext {
  request: Request;
  env: Env;
}

export const onRequest = async ({ request, env }: PagesContext): Promise<Response> => {
  const upstreamBase = env.RENDER_API_URL?.replace(/\/+$/, "");
  if (!upstreamBase) {
    return new Response(JSON.stringify({ detail: "RENDER_API_URL not configured" }), {
      status: 500,
      headers: { "content-type": "application/json" },
    });
  }

  const incomingUrl = new URL(request.url);
  const targetUrl = `${upstreamBase}${incomingUrl.pathname}${incomingUrl.search}`;

  const reqHeaders = new Headers(request.headers);
  reqHeaders.delete("host");

  const cookie = request.headers.get("cookie");
  if (cookie) {
    reqHeaders.set("cookie", cookie);
  }

  const hasBody = request.method !== "GET" && request.method !== "HEAD";
  const upstreamResponse = await fetch(targetUrl, {
    method: request.method,
    headers: reqHeaders,
    body: hasBody ? request.body : undefined,
    redirect: "manual",
  });

  const resHeaders = new Headers(upstreamResponse.headers);
  // Preserve multiple Set-Cookie headers intact for first-party auth cookies.
  const headersWithGetSetCookie = upstreamResponse.headers as Headers & {
    getSetCookie?: () => string[];
  };
  if (typeof headersWithGetSetCookie.getSetCookie === "function") {
    const setCookies = headersWithGetSetCookie.getSetCookie();
    if (setCookies.length > 0) {
      resHeaders.delete("set-cookie");
      for (const value of setCookies) {
        resHeaders.append("set-cookie", value);
      }
    }
  }

  return new Response(upstreamResponse.body, {
    status: upstreamResponse.status,
    statusText: upstreamResponse.statusText,
    headers: resHeaders,
  });
};
