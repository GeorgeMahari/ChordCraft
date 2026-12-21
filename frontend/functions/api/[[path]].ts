// Cloudflare Pages function for every /api/* request: see edge/proxy.ts.
import { proxy, type ProxyEnv } from "../../edge/proxy.ts";

export const onRequest = (context: { request: Request; env: ProxyEnv }): Promise<Response> => proxy(context.request, context.env);
