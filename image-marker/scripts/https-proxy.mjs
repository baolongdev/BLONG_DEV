import https from "node:https"
import http from "node:http"
import net from "node:net"
import fs from "node:fs"
import path from "node:path"
import { fileURLToPath } from "node:url"

const __dirname = path.dirname(fileURLToPath(import.meta.url))
const ROOT = path.resolve(__dirname, "..")

const PORT = Number(process.env.PROXY_PORT || 3443)
const TARGET_HOST = "127.0.0.1"
const TARGET_PORT = 3000

const options = {
  key: fs.readFileSync(path.join(ROOT, "certs/key.pem")),
  cert: fs.readFileSync(path.join(ROOT, "certs/cert.pem")),
}

const server = https.createServer(options, (req, res) => {
  const proxyReq = http.request(
    { hostname: TARGET_HOST, port: TARGET_PORT, path: req.url, method: req.method, headers: req.headers },
    (proxyRes) => {
      res.writeHead(proxyRes.statusCode, proxyRes.headers)
      proxyRes.pipe(res, { end: true })
    }
  )
  proxyReq.on("error", (err) => {
    console.error("[proxy]", err.message)
    if (!res.headersSent) res.writeHead(502)
    res.end("Bad Gateway")
  })
  req.pipe(proxyReq, { end: true })
})

// WebSocket / HMR support
server.on("upgrade", (req, socket, head) => {
  const proxySocket = net.connect(TARGET_PORT, TARGET_HOST, () => {
    const reqLine = `${req.method} ${req.url} HTTP/${req.httpVersion}\r\n`
    const headers = Object.entries(req.headers)
      .map(([k, v]) => `${k}: ${v}`)
      .join("\r\n")
    proxySocket.write(`${reqLine}${headers}\r\n\r\n`)
    if (head.length) proxySocket.write(head)
    socket.pipe(proxySocket)
    proxySocket.pipe(socket)
  })
  proxySocket.on("error", () => socket.destroy())
  socket.on("error", () => proxySocket.destroy())
})

server.listen(PORT, "0.0.0.0", () => {
  console.log(`[https-proxy] https://0.0.0.0:${PORT} → http://${TARGET_HOST}:${TARGET_PORT}`)
})
