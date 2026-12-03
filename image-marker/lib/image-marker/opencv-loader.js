/**
 * Load OpenCV.js for the browser.
 *
 * Priority:
 *  1. Already-ready window.cv
 *  2. Local /opencv/opencv.js  (from @techstark/opencv-js via postinstall)
 *  3. CDN fallbacks
 *
 * Note: modern builds often set window.cv to a Promise (or need onRuntimeInitialized).
 */

let loadPromise = null

const LOCAL_SRC = "/opencv/opencv.js"

const CDN_SOURCES = [
  "https://cdn.jsdelivr.net/npm/@techstark/opencv-js@4.10.0-release.1/dist/opencv.js",
  "https://unpkg.com/@techstark/opencv-js@4.10.0-release.1/dist/opencv.js",
  "https://docs.opencv.org/4.10.0/opencv.js",
]

function isCvReady(cv) {
  return !!(cv && typeof cv.Mat === "function")
}

/**
 * Normalize whatever the script put on window.cv into a ready module.
 * @param {any} candidate
 * @param {number} timeoutMs
 */
async function resolveCvModule(candidate, timeoutMs = 90000) {
  if (!candidate) {
    throw new Error("OpenCV global is missing after script load")
  }

  // Promise module (OpenCV 4.x/5.x UMD often does this)
  if (typeof candidate.then === "function") {
    const cv = await Promise.race([
      candidate,
      new Promise((_, reject) =>
        setTimeout(
          () => reject(new Error("OpenCV Promise timed out")),
          timeoutMs
        )
      ),
    ])
    if (isCvReady(cv)) return cv
    candidate = cv
  }

  if (isCvReady(candidate)) return candidate

  // Legacy: wait for onRuntimeInitialized
  return new Promise((resolve, reject) => {
    let settled = false
    const finish = (cv) => {
      if (settled) return
      if (!isCvReady(cv)) return
      settled = true
      clearInterval(poll)
      resolve(cv)
    }
    const fail = (msg) => {
      if (settled) return
      settled = true
      clearInterval(poll)
      reject(new Error(msg))
    }

    try {
      const prev = candidate.onRuntimeInitialized
      candidate.onRuntimeInitialized = () => {
        try {
          if (typeof prev === "function") prev()
        } catch {
          /* ignore */
        }
        finish(candidate)
      }
    } catch {
      /* ignore */
    }

    try {
      if (window.cv && window.cv !== candidate) {
        const prev = window.cv.onRuntimeInitialized
        window.cv.onRuntimeInitialized = () => {
          try {
            if (typeof prev === "function") prev()
          } catch {
            /* ignore */
          }
          finish(window.cv)
        }
      }
    } catch {
      /* ignore */
    }

    const started = Date.now()
    const poll = setInterval(() => {
      if (isCvReady(candidate)) {
        finish(candidate)
        return
      }
      if (isCvReady(window.cv)) {
        finish(window.cv)
        return
      }
      if (Date.now() - started > timeoutMs) {
        fail("OpenCV.js timed out while initializing WASM")
      }
    }, 40)
  })
}

/**
 * @param {string} src
 */
function injectScript(src) {
  return new Promise((resolve, reject) => {
    const existing = document.querySelector(`script[data-opencv-src="${CSS.escape(src)}"]`)
      || document.querySelector(`script[data-opencv-src="${src}"]`)

    if (existing) {
      if (existing.dataset.loaded === "1") {
        resolve()
        return
      }
      existing.addEventListener("load", () => resolve(), { once: true })
      existing.addEventListener(
        "error",
        () => reject(new Error(`Failed to load script: ${src}`)),
        { once: true }
      )
      return
    }

    const script = document.createElement("script")
    script.async = true
    script.dataset.opencv = "true"
    script.dataset.opencvSrc = src
    script.src = src
    script.onload = () => {
      script.dataset.loaded = "1"
      resolve()
    }
    script.onerror = () => {
      script.remove()
      reject(new Error(`Failed to load script: ${src}`))
    }
    document.body.appendChild(script)
  })
}

/**
 * @param {string[]} sources
 */
async function loadFromSources(sources) {
  const errors = []

  for (const src of sources) {
    try {
      // Drop a half-initialized global before trying a new source.
      if (window.cv && !isCvReady(window.cv) && typeof window.cv.then !== "function") {
        try {
          delete window.cv
        } catch {
          window.cv = undefined
        }
      }

      await injectScript(src)

      // Give the UMD wrapper a tick to assign globalThis.cv
      await new Promise((r) => setTimeout(r, 0))

      const cv = await resolveCvModule(window.cv)
      window.cv = cv
      console.info("[opencv] ready from", src)
      return cv
    } catch (err) {
      console.warn("[opencv] source failed:", src, err)
      errors.push(`${src}: ${err?.message || err}`)
      // Remove failed script tag so retry can re-inject
      document
        .querySelectorAll(`script[data-opencv-src="${src}"]`)
        .forEach((el) => el.remove())
      try {
        delete window.cv
      } catch {
        window.cv = undefined
      }
    }
  }

  throw new Error(
    `OpenCV.js failed to load from all sources.\n${errors.join("\n")}`
  )
}

/** Reset so UI "Retry" can run a fresh load. */
export function resetOpenCVLoad() {
  loadPromise = null
}

/**
 * @returns {Promise<any>}
 */
export function loadOpenCV() {
  if (typeof window === "undefined") {
    return Promise.reject(new Error("OpenCV only runs in the browser"))
  }

  if (isCvReady(window.cv)) {
    return Promise.resolve(window.cv)
  }

  // If a previous load left a pending Promise on window.cv, reuse it.
  if (window.cv && typeof window.cv.then === "function" && loadPromise) {
    return loadPromise
  }

  if (loadPromise) return loadPromise

  loadPromise = (async () => {
    try {
      try {
        return await loadFromSources([LOCAL_SRC])
      } catch (localErr) {
        console.warn("[opencv] local failed, trying CDN…", localErr)
      }
      return await loadFromSources(CDN_SOURCES)
    } catch (err) {
      loadPromise = null
      throw err
    }
  })()

  return loadPromise
}

export function getOpenCVLoadHint() {
  return "Loading OpenCV from /opencv/opencv.js (~13MB). First load can take a few seconds…"
}
