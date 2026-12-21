// next build's standalone server does not include static assets; copy them next to server.js
// so `node .next/standalone/server.js` serves the whole app (used by Selenium and Docker).
import { cpSync, existsSync } from "node:fs";

cpSync(".next/static", ".next/standalone/.next/static", { recursive: true });
if (existsSync("public")) cpSync("public", ".next/standalone/public", { recursive: true });
console.log("standalone output ready: node .next/standalone/server.js");
