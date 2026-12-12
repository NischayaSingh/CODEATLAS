import createClient from "openapi-fetch";
import type { paths, components } from "../api/schema";
export const api = createClient<paths>({ baseUrl: "/api" });
export type Node = components["schemas"]["Node"];
export type Edge = components["schemas"]["Edge"];
export type Atlas = components["schemas"]["Atlas"];
