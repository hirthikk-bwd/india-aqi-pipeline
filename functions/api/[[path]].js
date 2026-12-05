import { proxyRequest } from "../_lib/proxy.js";

export function onRequest({ request, env }) {
  return proxyRequest(request, env.API_ORIGIN);
}
