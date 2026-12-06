/**
 * Just enough Node typing for the guard test beside this file, and nothing else.
 *
 * This project is a browser bundle: `tsconfig.json` sets
 * `"types": ["vite/client"]` deliberately, so app code cannot reach for a Node
 * API and still typecheck. Adding `@types/node` to get two functions would widen
 * that for the whole app to serve one test — and would need a lockfile change
 * that CI's `npm ci` requires be made by npm rather than by hand.
 *
 * So the two functions the test actually calls are declared here. If a third is
 * ever needed, add it here too; if this list starts growing, that is the signal
 * that the dependency has become the honest answer after all.
 */
declare module "node:fs" {
  export function readFileSync(path: string | URL, encoding: "utf8"): string;
}

declare module "node:url" {
  export function fileURLToPath(url: string | URL): string;
}
