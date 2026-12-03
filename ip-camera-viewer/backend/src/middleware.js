/** 404 handler */
export function notFound(_req, res) {
  res.status(404).json({ ok: false, error: "Not found" });
}

/** Error handler tập trung — mọi route dùng next(err) */
// eslint-disable-next-line no-unused-vars
export function errorHandler(err, _req, res, _next) {
  const status = err.status || 502;
  if (status >= 500) {
    console.error("[error]", err.message);
  }
  if (res.headersSent) {
    return res.end();
  }
  res.status(status).json({
    ok: false,
    error: err.message || "Internal server error",
  });
}

/** Request logger tối giản (thay morgan, không thêm dependency) */
export function requestLogger(req, res, next) {
  // Bỏ log stream để tránh spam (kết nối giữ lâu)
  if (req.path.includes("/stream")) return next();
  const started = Date.now();
  res.on("finish", () => {
    console.log(
      `${req.method} ${req.originalUrl} ${res.statusCode} ${Date.now() - started}ms`
    );
  });
  next();
}
