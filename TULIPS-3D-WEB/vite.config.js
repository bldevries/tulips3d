import { defineConfig } from "vite";

// Deployed at an unpredictable subpath (e.g. https://visualization.surf.nl/tulips3d/),
// not necessarily the domain root. A relative base makes the built <script>/<link>
// tags (and any Vite-processed asset refs) resolve against the page's own directory
// instead of the domain root, so the app works under any subpath without a hardcoded
// value here.
export default defineConfig({
  base: "./",
});
