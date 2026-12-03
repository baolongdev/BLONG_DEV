import express from "express";
import cors from "cors";
import config from "./config.js";
import apiRouter from "./routes/api.js";
import { errorHandler, notFound, requestLogger } from "./middleware.js";

const app = express();

app.disable("x-powered-by");
app.use(cors({ origin: true }));
app.use(express.json({ limit: "64kb" }));
app.use(requestLogger);

app.use("/api", apiRouter);

app.use(notFound);
app.use(errorHandler);

const server = app.listen(config.port, config.host, () => {
  console.log(
    `Camera backend listening on http://${config.host}:${config.port} (${config.env})`
  );
  console.log(`Default local camera: ${config.local.device}`);
});

// MJPEG giữ kết nối lâu — tắt timeout mặc định (Node 18+ requestTimeout = 5 phút)
server.requestTimeout = 0;
server.headersTimeout = 0;
server.timeout = 0;

/** Graceful shutdown — đóng server sạch khi Ctrl+C / systemd stop */
for (const sig of ["SIGINT", "SIGTERM"]) {
  process.on(sig, () => {
    console.log(`\n${sig} received — shutting down…`);
    server.close(() => process.exit(0));
    // Kết nối stream giữ lâu → ép thoát sau 3s
    setTimeout(() => process.exit(0), 3000).unref();
  });
}
