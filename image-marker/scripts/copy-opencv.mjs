/**
 * Copy OpenCV.js into public/ so the app can load it same-origin
 * (no external CDN required).
 *
 *   node scripts/copy-opencv.mjs
 */
import { copyFileSync, existsSync, mkdirSync, statSync } from "node:fs"
import { dirname, join } from "node:path"
import { fileURLToPath } from "node:url"

const root = join(dirname(fileURLToPath(import.meta.url)), "..")
const src = join(root, "node_modules", "@techstark", "opencv-js", "dist", "opencv.js")
const destDir = join(root, "public", "opencv")
const dest = join(destDir, "opencv.js")

if (!existsSync(src)) {
  console.error("Missing dependency: @techstark/opencv-js")
  console.error("Run: npm install @techstark/opencv-js")
  process.exit(1)
}

mkdirSync(destDir, { recursive: true })
copyFileSync(src, dest)
const mb = (statSync(dest).size / (1024 * 1024)).toFixed(1)
console.log(`Copied OpenCV.js → public/opencv/opencv.js (${mb} MB)`)
