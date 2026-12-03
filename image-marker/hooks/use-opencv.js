"use client"

import { useCallback, useEffect, useState } from "react"
import {
  getOpenCVLoadHint,
  loadOpenCV,
  resetOpenCVLoad,
} from "@/lib/image-marker"

/**
 * Load OpenCV.js on the client (local public file + CDN fallback).
 * @returns {{
 *   cv: any,
 *   status: "idle" | "loading" | "ready" | "error",
 *   error: string | null,
 *   hint: string,
 *   reload: () => void,
 * }}
 */
export function useOpenCV() {
  const [cv, setCv] = useState(null)
  const [status, setStatus] = useState("idle")
  const [error, setError] = useState(null)
  const [attempt, setAttempt] = useState(0)

  const reload = useCallback(() => {
    resetOpenCVLoad()
    try {
      if (typeof window !== "undefined" && window.cv && !window.cv.Mat) {
        delete window.cv
      }
    } catch {
      /* ignore */
    }
    document
      .querySelectorAll("script[data-opencv]")
      .forEach((el) => el.remove())
    setCv(null)
    setError(null)
    setStatus("idle")
    setAttempt((n) => n + 1)
  }, [])

  useEffect(() => {
    let cancelled = false
    setStatus("loading")
    setError(null)

    loadOpenCV()
      .then((mod) => {
        if (cancelled) return
        setCv(mod)
        setStatus("ready")
      })
      .catch((err) => {
        if (cancelled) return
        console.error("[opencv]", err)
        setError(err?.message || String(err))
        setStatus("error")
      })

    return () => {
      cancelled = true
    }
  }, [attempt])

  return {
    cv,
    status,
    error,
    hint: getOpenCVLoadHint(),
    reload,
  }
}

