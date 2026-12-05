export async function proxyRequest(request, apiOrigin, fetcher = fetch) {
  if (!apiOrigin) {
    return new Response("API_ORIGIN is not configured", { status: 500 });
  }

  if (request.method !== "GET" && request.method !== "HEAD") {
    return new Response("Method Not Allowed", {
      status: 405,
      headers: { Allow: "GET, HEAD" },
    });
  }

  const incomingUrl = new URL(request.url);
  const upstreamUrl = new URL(apiOrigin);
  upstreamUrl.pathname = incomingUrl.pathname;
  upstreamUrl.search = incomingUrl.search;
  upstreamUrl.hash = "";

  const headers = new Headers();
  const accept = request.headers.get("Accept");
  if (accept) headers.set("Accept", accept);

  return fetcher(new Request(upstreamUrl, { method: request.method, headers }));
}
